import yaml

from config.resource_budget import ResourceBudgetResolver, classify_vram_class


def _load_cfg():
    with open("config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_classify_all_five_hardware_classes():
    assert classify_vram_class(4096) == "ENTRY"
    assert classify_vram_class(6144) == "BALANCED"
    assert classify_vram_class(8192) == "PERFORMANCE"
    assert classify_vram_class(12288) == "HIGH"
    assert classify_vram_class(16384) == "ULTRA"


def test_different_models_same_gpu_have_different_budgets():
    resolver = ResourceBudgetResolver(_load_cfg())
    olmoe = resolver.resolve("olmoe", vram_total_mb=6144, vram_free_mb=5955)
    qwen = resolver.resolve("qwen3vl", vram_total_mb=6144, vram_free_mb=5955)
    codegemma = resolver.resolve("codegemma", vram_total_mb=6144, vram_free_mb=5955)

    assert olmoe.hardware_class == "BALANCED"
    assert olmoe.effective_ngl == 99
    assert qwen.effective_ngl == 36
    assert codegemma.effective_ngl == 99
    assert olmoe.eligibility == "SAFE"
    assert qwen.eligibility == "SAFE"
    assert codegemma.eligibility == "SAFE"
    assert olmoe.active_model_policy == "single"


def test_same_model_different_hardware_classes():
    cfg = {
        "models": {
            "sample": {
                "provider": "llamacpp",
                "estimated_vram_mb": 4800,
                "context_size": 4096,
                "n_gpu_layers": 99,
            }
        }
    }
    resolver = ResourceBudgetResolver(cfg)
    entry = resolver.resolve("sample", vram_total_mb=4096, vram_free_mb=3600)
    high = resolver.resolve("sample", vram_total_mb=12288, vram_free_mb=11000)
    assert entry.eligibility == "UNSUITABLE"
    assert high.eligibility == "SAFE"


def test_unvalidated_model_missing_metadata():
    cfg = {"models": {"mystery": {"provider": "llamacpp"}}}
    resolver = ResourceBudgetResolver(cfg)
    b = resolver.resolve("mystery", vram_total_mb=6144, vram_free_mb=5955)
    assert b.eligibility == "UNVALIDATED"
    assert b.validation_status == "unvalidated"
