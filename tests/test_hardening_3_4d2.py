"""Deterministic concurrency and physical-alias tests for Hardening Patch 3-4D.2 (F-01)."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from config.resource_budget import ResourceBudgetResolver
from core.engine import EngineBusyError, EngineManager
from providers.base import InferenceRequest, InferenceResult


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


def test_alias_reuse_preserves_effective_context():
    resolver = ResourceBudgetResolver({
        "models": {
            "chat": {
                "provider": "litert_embedded",
                "estimated_vram_mb": 1320,
                "context_size": 2048,
                "validation_status": "validated",
            },
            "code": {
                "provider": "litert_embedded",
                "estimated_vram_mb": 1320,
                "context_size": 2048,
                "validation_status": "validated",
            },
        }
    })
    provider = MagicMock()
    engine = _make_engine(resolver, provider)

    # Initial load of chat
    asyncio.run(engine._ensure_model_loaded("chat"))
    assert engine.get_effective_context("chat") == 2048

    # Fast-path reuse by logical alias 'code' sharing same physical file
    provider.is_model_loaded = AsyncMock(return_value=True)
    asyncio.run(engine._ensure_model_loaded("code"))
    assert engine.get_effective_context("code") == 2048
    # Non-matching model must still return None
    assert engine.get_effective_context("olmoe") is None

    # Return to chat
    asyncio.run(engine._ensure_model_loaded("chat"))
    assert engine.get_effective_context("chat") == 2048


def test_streaming_blocks_concurrent_model_switch_and_cleans_up():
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
    started = asyncio.Event()
    release = asyncio.Event()

    async def _slow_stream(req):
        started.set()
        await release.wait()
        yield InferenceResult(text="done", finish_reason="stop", model_id=req.model_id)

    provider = MagicMock()
    provider.generate_stream = _slow_stream
    engine = _make_engine(resolver, provider)

    async def _run():
        req_a = InferenceRequest(model_id="chat", prompt="hi", messages=[{"role": "user", "content": "hi"}])

        async def _consume_a():
            return [c async for c in engine.generate_stream(req_a)]

        async def _switch_b():
            await started.wait()
            with pytest.raises(EngineBusyError):
                await engine._ensure_model_loaded("olmoe")
            release.set()

        chunks, _ = await asyncio.gather(_consume_a(), _switch_b())
        return chunks

    chunks = asyncio.run(_run())
    assert len(chunks) == 1
    assert chunks[0].text == "done"
    assert engine._is_generating is False
    assert engine._generating_model is None


def test_provider_exception_cleans_up_generating_state():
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

    async def _failing_stream(req):
        raise RuntimeError("provider exploded")
        yield  # pragma: no cover

    provider = MagicMock()
    provider.generate_stream = _failing_stream
    engine = _make_engine(resolver, provider)

    async def _run():
        req = InferenceRequest(model_id="chat", prompt="hi", messages=[{"role": "user", "content": "hi"}])
        with pytest.raises(RuntimeError, match="provider exploded"):
            async for _ in engine.generate_stream(req):
                pass

    asyncio.run(_run())
    assert engine._is_generating is False
    assert engine._generating_model is None


def test_cancelled_stream_cleans_up_generating_state():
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
    started = asyncio.Event()
    never = asyncio.Event()

    async def _infinite_stream(req):
        started.set()
        await never.wait()
        yield  # pragma: no cover

    provider = MagicMock()
    provider.generate_stream = _infinite_stream
    engine = _make_engine(resolver, provider)

    async def _run():
        req = InferenceRequest(model_id="chat", prompt="hi", messages=[{"role": "user", "content": "hi"}])
        task = asyncio.create_task(_drain(engine.generate_stream(req)))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    async def _drain(gen):
        async for _ in gen:
            pass

    asyncio.run(_run())
    assert engine._is_generating is False
    assert engine._generating_model is None
