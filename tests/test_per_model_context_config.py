"""Focused tests for Checkpoint 4 per-model context_size configuration."""

from pathlib import Path
import yaml


def _load_cfg() -> dict:
    return yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))


def test_config_yaml_per_model_context_sizes():
    cfg = _load_cfg()["models"]
    assert cfg["chat"]["context_size"] == 8192
    assert cfg["code"]["context_size"] == 8192
    assert cfg["reasoning"]["context_size"] == 8192
    assert cfg["codegemma"]["context_size"] == 4096
    assert cfg["olmoe"]["context_size"] == 4096
    assert cfg["qwen3vl"]["context_size"] == 2048


def test_litert_embedded_reads_per_model_context_size():
    src = Path("providers/litert_embedded.py").read_text(encoding="utf-8")
    assert 'model_cfg = settings.models.get(model_id, {})' in src
    assert 'raw_ctx = model_cfg.get("context_size")' in src
    assert "max_ctx = settings.max_context_length or 2048" in src
    assert "max_num_tokens=max_ctx" in src
