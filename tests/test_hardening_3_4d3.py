"""Deterministic request-scope execution_lease tests for Hardening Patch 3-4D.3 (F-01)."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from config.resource_budget import ResourceBudgetResolver
from core.engine import EngineBusyError, EngineManager, ExecutionSnapshot
from providers.base import InferenceRequest, InferenceResult
from runtime.coordinator.context_budget import ContextBudgetManager


def _make_engine(resolver, provider):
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
    engine = EngineManager(
        provider_registry=registry,
        hardware_info=hw,
        resource_resolver=resolver,
    )
    engine.register_model("chat", "models/gemma/gemma-4-E2B-it.litertlm", 1320, provider_id="litert_embedded")
    engine.register_model("code", "models/gemma/gemma-4-E2B-it.litertlm", 1320, provider_id="litert_embedded")
    engine.register_model("olmoe", "models/moe_poc/olmoe.gguf", 4388, provider_id="llamacpp")
    return engine


def test_lease_blocks_switch_between_allocation_and_provider_call():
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
    alloc_entered = asyncio.Event()
    b_attempted = asyncio.Event()

    async def _stream(req):
        yield InferenceResult(text="ok", finish_reason="stop", model_id=req.model_id)

    provider = MagicMock()
    provider.generate_stream = _stream
    engine = _make_engine(resolver, provider)

    async def _run():
        async def _req_a():
            async with engine.execution_lease("chat") as (prov, snap):
                assert isinstance(snap, ExecutionSnapshot)
                assert snap.model_id == "chat"
                assert snap.effective_context_budget == 2048
                assert snap.ctx_source == "resource_budget"
                alloc_entered.set()
                await b_attempted.wait()
                res = ContextBudgetManager().allocate(
                    effective_context_budget=snap.effective_context_budget,
                    reserved_output_tokens=64,
                    system_prompt="Sys",
                    messages=[{"role": "user", "content": "hi"}],
                )
                assert res.fits is True
                req = InferenceRequest(model_id=snap.model_id, prompt="hi", messages=res.messages)
                return [c async for c in prov.generate_stream(req)]

        async def _req_b():
            await alloc_entered.wait()
            with pytest.raises(EngineBusyError):
                await engine._ensure_model_loaded("olmoe")
            b_attempted.set()

        chunks, _ = await asyncio.gather(_req_a(), _req_b())
        return chunks

    chunks = asyncio.run(_run())
    assert len(chunks) == 1
    assert engine._is_generating is False
    assert engine._generating_model is None


def test_lease_overflow_skips_provider_and_releases():
    resolver = ResourceBudgetResolver({
        "models": {
            "chat": {
                "provider": "litert_embedded",
                "estimated_vram_mb": 1320,
                "context_size": 128,
                "validation_status": "validated",
            }
        }
    })
    provider = MagicMock()
    provider.generate_stream = MagicMock()
    engine = _make_engine(resolver, provider)

    async def _run():
        async with engine.execution_lease("chat") as (prov, snap):
            res = ContextBudgetManager().allocate(
                effective_context_budget=snap.effective_context_budget,
                reserved_output_tokens=64,
                system_prompt="Sys",
                messages=[{"role": "user", "content": "word " * 200}],
            )
            assert res.fits is False

    asyncio.run(_run())
    provider.generate_stream.assert_not_called()
    assert engine._is_generating is False
    assert engine._generating_model is None


def test_lease_cancellation_and_exception_release_state():
    resolver = ResourceBudgetResolver({
        "models": {
            "chat": {
                "provider": "litert_embedded",
                "estimated_vram_mb": 1320,
                "context_size": 2048,
                "validation_status": "validated",
            }
        }
    })
    provider = MagicMock()
    engine = _make_engine(resolver, provider)

    async def _run_cancel():
        entered = asyncio.Event()
        never = asyncio.Event()

        async def _holder():
            async with engine.execution_lease("chat"):
                entered.set()
                await never.wait()

        task = asyncio.create_task(_holder())
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(_run_cancel())
    assert engine._is_generating is False
    assert engine._generating_model is None

    # Subsequent request succeeds after cancellation
    async def _run_error():
        with pytest.raises(RuntimeError, match="boom"):
            async with engine.execution_lease("chat"):
                raise RuntimeError("boom")

    asyncio.run(_run_error())
    assert engine._is_generating is False
    assert engine._generating_model is None
