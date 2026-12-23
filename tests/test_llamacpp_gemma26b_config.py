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
    assert m["enable_thinking"] is False
    assert m["min_free_ram_mb"] == 6144
    assert m["experimental"] is True
    # Existing defaults untouched
    assert cfg["providers"]["active"] == "litert_embedded"
    assert cfg["providers"]["llamacpp"]["send_top_k"] is False
    assert cfg["providers"]["litert_embedded"]["apply_sampling"] is False


def test_enable_thinking_per_model_payload():
    from providers.base import InferenceRequest

    provider = LlamaCppProvider(
        server_bin_path="llama-server.exe",
        per_model_config={
            "gemma-4-26b-a4b": {"enable_thinking": False},
            "olmoe": {"n_gpu_layers": 99},
        },
    )
    req_26b = InferenceRequest(model_id="gemma-4-26b-a4b", prompt="Hola", max_tokens=32)
    payload_26b = provider._build_openai_payload(req_26b, stream=False)
    assert payload_26b["chat_template_kwargs"] == {"enable_thinking": False}

    req_olmoe = InferenceRequest(model_id="olmoe", prompt="Hola", max_tokens=32)
    payload_olmoe = provider._build_openai_payload(req_olmoe, stream=False)
    assert "chat_template_kwargs" not in payload_olmoe


def test_min_free_ram_guard_blocks_load(tmp_path, monkeypatch):
    import asyncio
    import pytest
    import providers.llamacpp_provider as mod

    model_file = tmp_path / "dummy.gguf"
    model_file.write_bytes(b"GGUF")
    monkeypatch.setattr(mod, "_get_available_ram_mb", lambda: 2048)

    provider = LlamaCppProvider(
        server_bin_path="llama-server.exe",
        per_model_config={"gemma-4-26b-a4b": {"min_free_ram_mb": 6144}},
    )
    with pytest.raises(RuntimeError, match="RAM insuficiente"):
        asyncio.run(provider.load_model("gemma-4-26b-a4b", str(model_file)))


def test_models_endpoint_marks_gemma26b_experimental():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.routes import router

    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    res = client.get("/v1/models")
    assert res.status_code == 200
    by_id = {m["id"]: m for m in res.json()["data"]}
    assert by_id["gemma-4-26b-a4b"]["experimental"] is True
    assert by_id["chat"]["experimental"] is False
    assert by_id["olmoe"]["experimental"] is False
