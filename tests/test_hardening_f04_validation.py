"""Focused tests for Hardening F-04 (explicit fail-closed validation_status)."""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
import yaml

from config.resource_budget import ResourceBudgetResolver
from core.engine import EngineManager


def _load_real_config() -> dict:
    return yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))


def _make_engine(resolver, provider):
    provider.is_model_loaded = AsyncMock(return_value=False)
    provider.get_loaded_models = AsyncMock(return_value=[])
    provider.unload_model = AsyncMock()
    provider.load_model = AsyncMock()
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
    engine.register_model("m1", "fake.gguf", 1000, provider_id="llamacpp")
    engine.register_model("m1_alias", "fake.gguf", 1000, provider_id="llamacpp")
    return engine


@pytest.mark.parametrize("model_id", ["chat", "code", "reasoning", "olmoe", "qwen3vl", "codegemma"])
def test_all_six_active_profiles_explicitly_validated(model_id):
    cfg = _load_real_config()
    assert cfg["models"][model_id].get("validation_status") == "validated"
    resolver = ResourceBudgetResolver(cfg)
    budget = resolver.resolve(model_id, vram_total_mb=6144, vram_free_mb=5500)
    assert budget.validation_status == "validated"
    assert budget.eligibility == "SAFE"


@pytest.mark.parametrize("raw_status", [None, "", "   ", "draft", "estimated", "discovered", "TRUE"])
def test_missing_empty_or_unknown_status_fails_closed(raw_status):
    model_cfg = {
        "provider": "llamacpp",
        "estimated_vram_mb": 1000,
        "n_gpu_layers": 10,
        "context_size": 2048,
    }
    if raw_status is not None:
        model_cfg["validation_status"] = raw_status
    resolver = ResourceBudgetResolver({"models": {"m1": model_cfg}})
    budget = resolver.resolve("m1", vram_total_mb=6144, vram_free_mb=5500)
    assert budget.validation_status == "unvalidated"
    assert budget.eligibility == "SAFE"  # eligibility stays separate from validation_status


def test_hw_override_explicit_empty_does_not_fallback_to_model_cfg():
    resolver = ResourceBudgetResolver({
        "models": {
            "m1": {
                "provider": "llamacpp",
                "estimated_vram_mb": 1000,
                "n_gpu_layers": 10,
                "context_size": 2048,
                "validation_status": "validated",
                "profiles": {
                    "BALANCED": {"validation_status": ""},
                },
            }
        }
    })
    budget = resolver.resolve("m1", vram_total_mb=6144, vram_free_mb=5500)
    assert budget.validation_status == "unvalidated"


def test_uppercase_and_whitespace_normalized():
    resolver = ResourceBudgetResolver({
        "models": {
            "m1": {
                "provider": "llamacpp",
                "estimated_vram_mb": 1000,
                "n_gpu_layers": 10,
                "validation_status": "  VALIDATED  ",
            }
        }
    })
    budget = resolver.resolve("m1", vram_total_mb=6144, vram_free_mb=5500)
    assert budget.validation_status == "validated"


@pytest.mark.parametrize("bad_status", ["unvalidated", "unsuitable", "estimated", ""])
def test_engine_blocks_any_non_validated_status_before_load(bad_status):
    provider = MagicMock()
    resolver = ResourceBudgetResolver({
        "models": {
            "m1": {
                "provider": "llamacpp",
                "estimated_vram_mb": 1000,
                "n_gpu_layers": 10,
                "validation_status": bad_status,
            }
        }
    })
    engine = _make_engine(resolver, provider)
    with pytest.raises(RuntimeError, match="rejected by ResourceBudgetResolver"):
        asyncio.run(engine._ensure_model_loaded("m1"))
    provider.load_model.assert_not_awaited()
    assert engine._active_model is None
    assert engine._last_resource_budget is None


def test_validated_with_insufficient_vram_still_rejected():
    provider = MagicMock()
    resolver = ResourceBudgetResolver({
        "models": {
            "m1": {
                "provider": "llamacpp",
                "estimated_vram_mb": 9000,
                "n_gpu_layers": 99,
                "validation_status": "validated",
            }
        }
    })
    engine = _make_engine(resolver, provider)
    with pytest.raises(RuntimeError, match="rejected by ResourceBudgetResolver"):
        asyncio.run(engine._ensure_model_loaded("m1"))
    provider.load_model.assert_not_awaited()
    assert engine._active_model is None
