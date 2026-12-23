"""Unit tests for Fase 1.1: LlamaCppProvider send_top_k flag (default False)."""

from providers.base import InferenceRequest
from providers.llamacpp_provider import LlamaCppProvider


def _make_req(top_k=10):
    return InferenceRequest(
        request_id="req-topk",
        model_id="olmoe",
        prompt="hola",
        messages=[{"role": "user", "content": "hola"}],
        temperature=0.1,
        top_p=0.9,
        top_k=top_k,
        max_tokens=128,
    )


def test_default_flag_false_omits_top_k():
    provider = LlamaCppProvider()
    payload = provider._build_openai_payload(_make_req(top_k=10), stream=True)
    assert "top_k" not in payload
    assert payload == {
        "model": "olmoe",
        "messages": [{"role": "user", "content": "hola"}],
        "temperature": 0.1,
        "max_tokens": 128,
        "top_p": 0.9,
        "stream": True,
    }


def test_flag_true_includes_positive_top_k():
    provider = LlamaCppProvider(send_top_k=True)
    payload = provider._build_openai_payload(_make_req(top_k=10), stream=False)
    assert payload["top_k"] == 10


def test_flag_true_skips_non_positive_or_none_top_k():
    provider = LlamaCppProvider(send_top_k=True)
    assert "top_k" not in provider._build_openai_payload(_make_req(top_k=0), stream=True)
    assert "top_k" not in provider._build_openai_payload(_make_req(top_k=-5), stream=True)
    assert "top_k" not in provider._build_openai_payload(_make_req(top_k=None), stream=True)
