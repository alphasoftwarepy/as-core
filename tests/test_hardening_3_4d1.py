"""Focused regression tests for Hardening Patch 3-4D.1 (F-01, F-02, F-04)."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from config.resource_budget import ResourceBudgetResolver
from core.engine import EngineManager
from runtime.coordinator.context_budget import ContextBudgetManager


# ---------------------------------------------------------------------------
# F-02: System prompt duplicate token accounting
# ---------------------------------------------------------------------------

def test_f02_only_system_prompt():
    mgr = ContextBudgetManager()
    res = mgr.allocate(
        effective_context_budget=512,
        reserved_output_tokens=64,
        system_prompt="You are helpful.",
        messages=[{"role": "user", "content": "hi"}],
    )
    expected = (4 + mgr.count_tokens("You are helpful.")) + (4 + mgr.count_tokens("hi"))
    assert res.fits is True
    assert res.estimated_input_tokens == expected


def test_f02_only_inline_system():
    mgr = ContextBudgetManager()
    res = mgr.allocate(
        effective_context_budget=512,
        reserved_output_tokens=64,
        system_prompt="",
        messages=[
            {"role": "system", "content": "You are helpful."},
            {"role": "user", "content": "hi"},
        ],
    )
    expected = (4 + mgr.count_tokens("You are helpful.")) + (4 + mgr.count_tokens("hi"))
    assert res.fits is True
    assert res.estimated_input_tokens == expected


def test_f02_equivalent_inline_system_not_double_counted():
    mgr = ContextBudgetManager()
    sys_text = "You are AS-Core."
    res = mgr.allocate(
        effective_context_budget=512,
        reserved_output_tokens=64,
        system_prompt=sys_text,
        messages=[
            {"role": "system", "content": f"  {sys_text}  "},
            {"role": "user", "content": "hi"},
        ],
    )
    expected = (4 + mgr.count_tokens(sys_text)) + (4 + mgr.count_tokens("hi"))
    assert res.fits is True
    assert res.estimated_input_tokens == expected
    assert len([m for m in res.messages if m["role"] == "system"]) == 1


def test_f02_different_inline_system_both_counted():
    mgr = ContextBudgetManager()
    res = mgr.allocate(
        effective_context_budget=512,
        reserved_output_tokens=64,
        system_prompt="Sys A",
        messages=[
            {"role": "system", "content": "Sys B"},
            {"role": "user", "content": "hi"},
        ],
    )
    expected = (
        (4 + mgr.count_tokens("Sys A"))
        + (4 + mgr.count_tokens("Sys B"))
        + (4 + mgr.count_tokens("hi"))
    )
    assert res.fits is True
    assert res.estimated_input_tokens == expected


def test_f02_multiple_inline_systems_dedup_only_once():
    mgr = ContextBudgetManager()
    res = mgr.allocate(
        effective_context_budget=512,
        reserved_output_tokens=64,
        system_prompt="Sys A",
        messages=[
            {"role": "system", "content": "Sys A"},
            {"role": "system", "content": "Sys A"},
            {"role": "user", "content": "hi"},
        ],
    )
    expected = (
        (4 + mgr.count_tokens("Sys A")) * 2
        + (4 + mgr.count_tokens("hi"))
    )
    assert res.fits is True
    assert res.estimated_input_tokens == expected


def test_f02_real_overflow_after_dedup():
    mgr = ContextBudgetManager()
    sys_text = "System " * 60
    res = mgr.allocate(
        effective_context_budget=128,
        reserved_output_tokens=64,
        system_prompt=sys_text,
        messages=[
            {"role": "system", "content": sys_text},
            {"role": "user", "content": "hi"},
        ],
    )
    assert res.fits is False


# ---------------------------------------------------------------------------
# F-04: Numeric metadata validation bounds
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad_vram", [0, -1, -512, "invalid", False])
def test_f04_invalid_estimated_vram_rejected(bad_vram):
    resolver = ResourceBudgetResolver({
        "models": {
            "m1": {
                "provider": "llamacpp",
                "estimated_vram_mb": bad_vram,
                "n_gpu_layers": 10,
                "context_size": 2048,
            }
        }
    })
    budget = resolver.resolve("m1", vram_total_mb=6144, vram_free_mb=5500)
    assert budget.estimated_model_vram_mb is None
    assert budget.eligibility == "UNVALIDATED"
    assert budget.validation_status == "unvalidated"


@pytest.mark.parametrize("bad_ctx", [0, -100, "bad", True])
def test_f04_invalid_context_size_ignored(bad_ctx):
    resolver = ResourceBudgetResolver({
        "models": {
            "m1": {
                "provider": "litert_embedded",
                "estimated_vram_mb": 1320,
                "context_size": bad_ctx,
            }
        }
    })
    budget = resolver.resolve("m1", vram_total_mb=6144, vram_free_mb=5500)
    assert budget.effective_context_budget == 2048


# ---------------------------------------------------------------------------
# F-01: Budget published only after successful load & cleared on failure
# ---------------------------------------------------------------------------

def _make_engine(resolver, provider):
    provider.is_model_loaded = AsyncMock(return_value=False)
    provider.get_loaded_models = AsyncMock(return_value=[])
    registry = MagicMock()
    registry.get.return_value = provider
    registry.get_provider.return_value = provider
    registry.get_active_name.return_value = "llamacpp"
    hw = MagicMock()
    hw.gpu.vram_total_mb = 6144
    hw.gpu.vram_free_mb = 5500
    engine = EngineManager(
        provider_registry=registry,
        hardware_info=hw,
        resource_resolver=resolver,
    )
    engine.register_model("m_ok", "fake.gguf", 1000, provider_id="llamacpp")
    engine.register_model("m_bad", "fake_bad.gguf", 1000, provider_id="llamacpp")
    return engine


def test_f01_budget_cleared_on_validation_rejection():
    provider = MagicMock()
    provider.load_model = AsyncMock()
    provider.unload_model = AsyncMock()
    provider.is_loaded = MagicMock(return_value=False)

    resolver = ResourceBudgetResolver({
        "models": {
            "m_bad": {
                "provider": "llamacpp",
                "estimated_vram_mb": 1000,
                "n_gpu_layers": 10,
                "validation_status": "unvalidated",
            }
        }
    })
    engine = _make_engine(resolver, provider)
    with pytest.raises(RuntimeError, match="rejected by ResourceBudgetResolver"):
        asyncio.run(engine._ensure_model_loaded("m_bad"))

    assert engine._last_resource_budget is None
    assert engine.get_effective_context("m_bad") is None
    provider.load_model.assert_not_awaited()


def test_f01_budget_cleared_on_load_failure():
    provider = MagicMock()
    provider.load_model = AsyncMock(side_effect=RuntimeError("boom"))
    provider.unload_model = AsyncMock()
    provider.is_loaded = MagicMock(return_value=False)

    resolver = ResourceBudgetResolver({
        "models": {
            "m_ok": {
                "provider": "llamacpp",
                "estimated_vram_mb": 1000,
                "n_gpu_layers": 10,
                "context_size": 2048,
                "validation_status": "validated",
            }
        }
    })
    engine = _make_engine(resolver, provider)
    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(engine._ensure_model_loaded("m_ok"))

    assert engine._last_resource_budget is None
    assert engine.get_effective_context("m_ok") is None


def test_f01_budget_published_after_load_and_encapsulated():
    provider = MagicMock()
    provider.load_model = AsyncMock()
    provider.unload_model = AsyncMock()
    provider.is_loaded = MagicMock(return_value=False)

    resolver = ResourceBudgetResolver({
        "models": {
            "m_ok": {
                "provider": "llamacpp",
                "estimated_vram_mb": 1000,
                "n_gpu_layers": 10,
                "context_size": 2048,
                "validation_status": "validated",
            }
        }
    })
    engine = _make_engine(resolver, provider)
    asyncio.run(engine._ensure_model_loaded("m_ok"))

    assert engine.get_effective_context("m_ok") == 2048
    assert engine.get_effective_context("other_model") is None
