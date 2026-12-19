"""Deterministic concurrency tests T1-T8 for Hardening Validation 3-4D.7 (F-01)."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from api.models import ChatCompletionRequest, ChatMessage
from config.resource_budget import ResourceBudgetResolver
from core.engine import EngineBusyError, EngineManager
from providers.base import InferenceRequest, InferenceResult
from runtime.coordinator.agent import AgentControlRunner
from runtime.coordinator.context_budget import ContextBudgetManager


def _make_engine(provider):
    provider.is_model_loaded = AsyncMock(return_value=False)
    provider.get_loaded_models = AsyncMock(return_value=[])
    provider.unload_model = AsyncMock()
    provider.load_model = AsyncMock()
    registry = MagicMock()
    registry.get.return_value = provider
    registry.get_provider.return_value = provider
    registry.get_active_name.return_value = "litert_embedded"
    hw = MagicMock()
    hw.gpu.vram_total_mb = 6144
    hw.gpu.vram_free_mb = 5500
    resolver = ResourceBudgetResolver({
        "models": {
            "chat": {
                "provider": "litert_embedded",
                "estimated_vram_mb": 1320,
                "context_size": 2048,
                "validation_status": "validated",
            },
            "olmoe": {
                "provider": "llamacpp",
                "estimated_vram_mb": 4388,
                "n_gpu_layers": 99,
                "context_size": 2048,
                "validation_status": "validated",
            },
        }
    })
    engine = EngineManager(
        provider_registry=registry,
        hardware_info=hw,
        resource_resolver=resolver,
    )
    engine.register_model("chat", "models/gemma/gemma-4-E2B-it.litertlm", 1320, provider_id="litert_embedded")
    engine.register_model("olmoe", "models/moe_poc/olmoe.gguf", 4388, provider_id="llamacpp")
    return engine


def _body(text="hi"):
    return ChatCompletionRequest(model="chat", messages=[ChatMessage(role="user", content=text)])


def _req(model_id="chat", text="hi"):
    return InferenceRequest(model_id=model_id, prompt=text, messages=[{"role": "user", "content": text}])


# T1 — Non-streaming concurrency under execution_lease
def test_t1_non_streaming_blocks_model_switch():
    entered = asyncio.Event()
    release = asyncio.Event()

    async def _gen(req):
        entered.set()
        await release.wait()
        return InferenceResult(text="hello", finish_reason="stop", model_id=req.model_id)

    provider = MagicMock()
    provider.generate = _gen
    engine = _make_engine(provider)
    runner = AgentControlRunner(engine)

    async def _run():
        async def _a():
            async with engine.execution_lease("chat") as (prov, snap):
                return await runner.run_inference_loop(
                    db=None,
                    body=_body(),
                    inference_request=_req(snap.model_id),
                    capability_gate_open=False,
                    leased_provider=prov,
                )

        async def _b():
            await entered.wait()
            with pytest.raises(EngineBusyError):
                await engine._ensure_model_loaded("olmoe")
            release.set()

        resp, _ = await asyncio.gather(_a(), _b())
        return resp

    resp = asyncio.run(_run())
    assert resp.choices[0].message.content == "hello"
    assert engine._is_generating is False
    assert engine._generating_model is None


# T2 — Capability-gate streaming concurrency under execution_lease
def test_t2_capability_gate_streaming_blocks_model_switch():
    entered = asyncio.Event()
    release = asyncio.Event()

    async def _stream(req):
        entered.set()
        await release.wait()
        yield InferenceResult(text="streamed", finish_reason="stop", model_id=req.model_id)

    provider = MagicMock()
    provider.generate_stream = _stream
    engine = _make_engine(provider)
    runner = AgentControlRunner(engine)

    async def _run():
        async def _a():
            chunks = []
            async with engine.execution_lease("chat") as (prov, snap):
                async for c in runner.run_inference_loop_stream(
                    db=None,
                    body=_body(),
                    inference_request=_req(snap.model_id),
                    capability_gate_open=True,
                    leased_provider=prov,
                ):
                    chunks.append(c)
            return chunks

        async def _b():
            await entered.wait()
            with pytest.raises(EngineBusyError):
                await engine._ensure_model_loaded("olmoe")
            release.set()

        chunks, _ = await asyncio.gather(_a(), _b())
        return chunks

    chunks = asyncio.run(_run())
    assert any("streamed" in c.text for c in chunks)
    assert engine._is_generating is False
    assert engine._generating_model is None


# T3 — Agent multi-iteration uses same leased provider, no double guard
def test_t3_agent_multi_iteration_same_provider():
    calls = []

    async def _gen(req):
        calls.append(req.model_id)
        if len(calls) == 1:
            return InferenceResult(text="step1", finish_reason="stop", model_id=req.model_id)
        return InferenceResult(text="step2", finish_reason="stop", model_id=req.model_id)

    provider = MagicMock()
    provider.generate = _gen
    engine = _make_engine(provider)
    engine.generate = AsyncMock(side_effect=AssertionError("must not re-enter engine.generate"))
    runner = AgentControlRunner(engine)
    runner.execute_capability = AsyncMock(return_value={"success": True, "output": "tool-ok"})

    fake_call = {"capability": "fs", "action": "read", "params": {}}

    async def _run():
        with patch("runtime.coordinator.agent.parse_capability_call", side_effect=[fake_call, None]):
            async with engine.execution_lease("chat") as (prov, snap):
                return await runner.run_inference_loop(
                    db=None,
                    body=_body(),
                    inference_request=_req(snap.model_id),
                    capability_gate_open=True,
                    leased_provider=prov,
                )

    resp = asyncio.run(_run())
    assert calls == ["chat", "chat"]
    assert "step1" in resp.choices[0].message.content
    assert "step2" in resp.choices[0].message.content
    engine.generate.assert_not_called()
    assert engine._is_generating is False


# T4 — Tool execution blocks concurrent model switch
def test_t4_tool_execution_blocks_model_switch():
    tool_entered = asyncio.Event()
    tool_release = asyncio.Event()
    calls = []

    async def _gen(req):
        calls.append(req.model_id)
        return InferenceResult(text="ok", finish_reason="stop", model_id=req.model_id)

    async def _exec_cap(*args, **kwargs):
        tool_entered.set()
        await tool_release.wait()
        return {"success": True, "output": "done"}

    provider = MagicMock()
    provider.generate = _gen
    engine = _make_engine(provider)
    runner = AgentControlRunner(engine)
    runner.execute_capability = _exec_cap
    fake_call = {"capability": "fs", "action": "read", "params": {}}

    async def _run():
        async def _a():
            with patch("runtime.coordinator.agent.parse_capability_call", side_effect=[fake_call, None]):
                async with engine.execution_lease("chat") as (prov, snap):
                    return await runner.run_inference_loop(
                        db=None,
                        body=_body(),
                        inference_request=_req(snap.model_id),
                        capability_gate_open=True,
                        leased_provider=prov,
                    )

        async def _b():
            await tool_entered.wait()
            with pytest.raises(EngineBusyError):
                await engine._ensure_model_loaded("olmoe")
            tool_release.set()

        await asyncio.gather(_a(), _b())

    asyncio.run(_run())
    assert calls == ["chat", "chat"]
    assert engine._is_generating is False
    assert engine._generating_model is None


# T5 — Cancellation during leased agent inference cleans up state
def test_t5_cancellation_cleans_up_state():
    entered = asyncio.Event()
    never = asyncio.Event()

    async def _gen(req):
        entered.set()
        await never.wait()
        return InferenceResult(text="never", finish_reason="stop", model_id=req.model_id)

    provider = MagicMock()
    provider.generate = _gen
    engine = _make_engine(provider)
    runner = AgentControlRunner(engine)

    async def _run():
        async def _a():
            async with engine.execution_lease("chat") as (prov, snap):
                return await runner.run_inference_loop(
                    db=None,
                    body=_body(),
                    inference_request=_req(snap.model_id),
                    capability_gate_open=False,
                    leased_provider=prov,
                )

        task = asyncio.create_task(_a())
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(_run())
    assert engine._is_generating is False
    assert engine._generating_model is None


# T6 — Provider exception cleans up state and allows subsequent run
def test_t6_provider_exception_allows_recovery():
    calls = 0

    async def _gen(req):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("boom")
        return InferenceResult(text="recovered", finish_reason="stop", model_id=req.model_id)

    provider = MagicMock()
    provider.generate = _gen
    engine = _make_engine(provider)
    runner = AgentControlRunner(engine)

    async def _run():
        with pytest.raises(RuntimeError, match="boom"):
            async with engine.execution_lease("chat") as (prov, snap):
                await runner.run_inference_loop(
                    db=None,
                    body=_body(),
                    inference_request=_req(snap.model_id),
                    capability_gate_open=False,
                    leased_provider=prov,
                )
        assert engine._is_generating is False
        assert engine._generating_model is None
        async with engine.execution_lease("chat") as (prov, snap):
            return await runner.run_inference_loop(
                db=None,
                body=_body(),
                inference_request=_req(snap.model_id),
                capability_gate_open=False,
                leased_provider=prov,
            )

    resp = asyncio.run(_run())
    assert resp.choices[0].message.content == "recovered"
    assert engine._is_generating is False


# T7 — Overflow skips provider and releases lease
def test_t7_overflow_skips_provider_and_releases_lease():
    provider = MagicMock()
    provider.generate = AsyncMock()
    engine = _make_engine(provider)

    async def _run():
        async with engine.execution_lease("chat") as (prov, snap):
            res = ContextBudgetManager().allocate(
                effective_context_budget=128,
                reserved_output_tokens=64,
                system_prompt="Sys",
                messages=[{"role": "user", "content": "word " * 200}],
            )
            assert res.fits is False

    asyncio.run(_run())
    provider.generate.assert_not_awaited()
    assert engine._is_generating is False
    assert engine._generating_model is None


# T8 — Legacy path (leased_provider=None) still calls engine.generate
def test_t8_legacy_path_calls_engine_generate():
    engine = MagicMock()
    engine.generate = AsyncMock(return_value=InferenceResult(text="legacy", finish_reason="stop", model_id="chat"))
    runner = AgentControlRunner(engine)

    resp = asyncio.run(
        runner.run_inference_loop(
            db=None,
            body=_body(),
            inference_request=_req("chat"),
            capability_gate_open=False,
            leased_provider=None,
        )
    )
    assert resp.choices[0].message.content == "legacy"
    engine.generate.assert_awaited_once()
