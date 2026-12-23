"""Unit tests for Fase 1.2: LiteRTEmbeddedProvider apply_sampling flag (default False)."""

import asyncio
import logging
from types import SimpleNamespace

import providers.litert_embedded as le
from providers.base import InferenceRequest
from providers.litert_embedded import LiteRTEmbeddedProvider


class _FakeSamplerConfig:
    def __init__(self, top_k=None, top_p=None, temperature=None):
        if top_k is not None and (not isinstance(top_k, int) or top_k <= 0):
            raise ValueError(f"top_k must be positive int, got {top_k}")
        if top_p is not None and not (0 <= top_p <= 1):
            raise ValueError(f"top_p out of range: {top_p}")
        if temperature is not None and temperature < 0:
            raise ValueError(f"temperature must be >= 0: {temperature}")
        self.top_k = top_k
        self.top_p = top_p
        self.temperature = temperature


class _FakeConv:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def send_message_stream(self, query):
        yield {"content": [{"text": "ok"}]}
        yield {"content": [], "finish_reason": "stop"}


class _FakeEngine:
    def __init__(self):
        self.last_kwargs = None

    def create_conversation(self, **kwargs):
        self.last_kwargs = kwargs
        return _FakeConv()


def _make_req(temp=0.1, top_k=10, top_p=0.9, max_tokens=256):
    return InferenceRequest(
        request_id="req-s",
        model_id="chat",
        prompt="hola",
        messages=[{"role": "user", "content": "hola"}],
        temperature=temp,
        top_k=top_k,
        top_p=top_p,
        max_tokens=max_tokens,
    )


def _drain(provider, req):
    async def _run():
        return [c async for c in provider.generate_stream(req)]
    return asyncio.run(_run())


def test_flag_false_preserves_legacy_kwargs(monkeypatch):
    monkeypatch.setattr(le, "litert_lm", SimpleNamespace(SamplerConfig=_FakeSamplerConfig))
    eng = _FakeEngine()
    p = LiteRTEmbeddedProvider(apply_sampling=False)
    p._engine = eng
    p._loaded_model_id = "chat"

    out = _drain(p, _make_req())
    assert eng.last_kwargs == {"messages": []}
    assert out[0].text == "ok"
    assert out[-1].finish_reason == "stop"


def test_flag_true_passes_sampler_config_and_max_output_tokens(monkeypatch, caplog):
    monkeypatch.setattr(le, "litert_lm", SimpleNamespace(SamplerConfig=_FakeSamplerConfig))
    eng = _FakeEngine()
    p = LiteRTEmbeddedProvider(apply_sampling=True)
    p._engine = eng
    p._loaded_model_id = "chat"

    with caplog.at_level(logging.INFO):
        out = _drain(p, _make_req(temp=0.1, top_k=10, top_p=0.9, max_tokens=128))

    assert "sampler_config" in eng.last_kwargs
    sc = eng.last_kwargs["sampler_config"]
    assert (sc.temperature, sc.top_k, sc.top_p) == (0.1, 10, 0.9)
    assert eng.last_kwargs["max_output_tokens"] == 128
    assert any("[PARAM-APPLY] provider=litert applied=True" in m for m in caplog.messages)
    assert out[-1].finish_reason == "stop"


def test_invalid_value_logs_and_falls_back_without_sampler(monkeypatch, caplog):
    monkeypatch.setattr(le, "litert_lm", SimpleNamespace(SamplerConfig=_FakeSamplerConfig))
    eng = _FakeEngine()
    p = LiteRTEmbeddedProvider(apply_sampling=True)
    p._engine = eng
    p._loaded_model_id = "chat"

    with caplog.at_level(logging.WARNING):
        out = _drain(p, _make_req(temp=-1.0, top_k=10, top_p=0.9, max_tokens=64))

    assert "sampler_config" not in eng.last_kwargs
    assert eng.last_kwargs["max_output_tokens"] == 64
    assert any("[PARAM-APPLY] provider=litert applied=false" in m for m in caplog.messages)
    assert out[-1].finish_reason == "stop"


def test_type_error_logs_and_falls_back_without_sampler(monkeypatch, caplog):
    def _bad_sampler(**kwargs):
        raise TypeError("unexpected kwarg")

    monkeypatch.setattr(le, "litert_lm", SimpleNamespace(SamplerConfig=_bad_sampler))
    eng = _FakeEngine()
    p = LiteRTEmbeddedProvider(apply_sampling=True)
    p._engine = eng
    p._loaded_model_id = "chat"

    with caplog.at_level(logging.WARNING):
        out = _drain(p, _make_req())

    assert "sampler_config" not in eng.last_kwargs
    assert any("[PARAM-APPLY] provider=litert applied=false" in m for m in caplog.messages)
    assert out[-1].finish_reason == "stop"
