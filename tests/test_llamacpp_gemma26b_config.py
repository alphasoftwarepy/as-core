"""Unit tests for LlamaCppProvider B2 overrides and gemma-4-26b-a4b registration."""

import os
import yaml

from providers.llamacpp_provider import LlamaCppProvider


def test_existing_model_cmd_unchanged():
    provider = LlamaCppProvider(
        server_bin_path="llama-server.exe",
        host="127.0.0.1",
        port=8766,
        n_gpu_layers=10,
        context_size=2048,
        per_model_config={
            "olmoe": {"n_gpu_layers": 99, "context_size": 4096},
        },
    )
    cmd = provider._build_load_cmd("olmoe", "olmoe.gguf")
    assert cmd == [
        "llama-server.exe",
        "-m", "olmoe.gguf",
        "-ngl", "99",
        "-c", "4096",
        "--host", "127.0.0.1",
        "--port", "8766",
    ]


def test_gemma26b_b2_flags_and_mmproj_off_by_default():
    provider = LlamaCppProvider(
        server_bin_path="llama-server.exe",
        host="127.0.0.1",
        port=8766,
        per_model_config={
            "gemma-4-26b-a4b": {
                "n_gpu_layers": 99,
                "context_size": 1024,
                "cpu_moe": True,
                "fit": "on",
                "fit_target": 512,
                "mmproj_enabled": False,
                "mmproj_path": "mmproj.gguf",
                "mmproj_offload": False,
            },
        },
    )
    cmd = provider._build_load_cmd("gemma-4-26b-a4b", "gemma26b.gguf")
    assert "--cpu-moe" in cmd
    assert cmd[cmd.index("-ngl") + 1] == "99"
    assert cmd[cmd.index("-c") + 1] == "1024"
    assert cmd[cmd.index("--fit") + 1] == "on"
    assert cmd[cmd.index("--fit-target") + 1] == "512"
    assert "--mmproj" not in cmd


def test_mmproj_enabled_respects_offload_flag(tmp_path):
    mmproj = tmp_path / "mmproj.gguf"
    mmproj.write_bytes(b"GGUF")
    provider = LlamaCppProvider(
        server_bin_path="llama-server.exe",
        per_model_config={
            "gemma-4-26b-a4b": {
                "n_gpu_layers": 99,
                "context_size": 1024,
                "cpu_moe": True,
                "mmproj_enabled": True,
                "mmproj_path": str(mmproj),
                "mmproj_offload": False,
            },
        },
    )
    cmd = provider._build_load_cmd("gemma-4-26b-a4b", "gemma26b.gguf")
    assert "--mmproj" in cmd
    assert cmd[cmd.index("--mmproj") + 1] == str(mmproj)
    assert "--no-mmproj-offload" in cmd


def test_config_yaml_registers_gemma26b_experimentally():
    cfg_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.yaml")
    with open(cfg_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    models = cfg["models"]
    assert "gemma-4-26b-a4b" in models
    m = models["gemma-4-26b-a4b"]
    assert m["provider"] == "llamacpp"
    assert m["type"] == "moe_experimental"
    assert m["validation_status"] == "validated"
    assert m["cpu_moe"] is True
    assert m["n_gpu_layers"] == 99
    assert m["fit"] == "on"
    assert m["fit_target"] == 512
    assert m["context_size"] == 1024
    assert m["mmproj_enabled"] is False
    # Existing defaults untouched
    assert cfg["providers"]["active"] == "litert_embedded"
    assert cfg["providers"]["llamacpp"]["send_top_k"] is False
    assert cfg["providers"]["litert_embedded"]["apply_sampling"] is False
