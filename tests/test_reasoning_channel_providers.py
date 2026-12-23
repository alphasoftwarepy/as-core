"""Unit tests for Fase 2.1: LiteRT ThinkingConfig, KV-cache filter, and channels['thought'] extraction."""

import asyncio
from types import SimpleNamespace

import providers.litert_embedded as le
from providers.base import InferenceRequest
from providers.litert_embedded import LiteRTEmbeddedProvider


class _FakeThinkingConfig:
    def __init__(self, enable_thinking=True, thinking_token_budget=-1):
        self.enable_thinking = enable_thinking
        self.thinking_token_budget = thinking_token_budget


class _FakeMsg:
    def __init__(self, contents, channels=None):
        self.contents = contents
        self.channels = channels or {}


class _FakeConv:
    def __init__(self, chunks):
        self._chunks = chunks

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def send_message_stream(self, query):
        yield from self._chunks


class _FakeEngine:
    def __init__(self, chunks):
        self.chunks = chunks
        self.last_kwargs = None

    def create_conversation(self, **kwargs):
        self.last_kwargs = kwargs
        return _FakeConv(self.chunks)


def _req(mid="chat"):
    return InferenceRequest(
        request_id="req-r",
        model_id=mid,
        prompt="2+2?",
        messages=[{"role": "user", "content": "2+2?"}],
        max_tokens=128,
    )


def _drain(provider, req):
    async def _run():
        return [c async for c in provider.generate_stream(req)]
    return asyncio.run(_run())


def test_thinking_off_is_default_and_clean(monkeypatch):
    monkeypatch.setattr(le, "litert_lm", SimpleNamespace(ThinkingConfig=_FakeThinkingConfig))
    eng = _FakeEngine([{"content": [{"text": "4"}]}, {"content": [], "finish_reason": "stop"}])
    p = LiteRTEmbeddedProvider(reasoning_config={"chat": {"thinking": "off"}})
    p._engine = eng
    p._loaded_model_id = "chat"

    out = _drain(p, _req("chat"))
    assert "thinking_config" not in eng.last_kwargs
    assert "filter_channel_content_from_kv_cache" not in eng.last_kwargs
    assert "".join(c.text for c in out) == "4"
    assert "".join(c.reasoning_text for c in out) == ""


def test_thinking_on_extracts_thought_channel_separately(monkeypatch):
    monkeypatch.setattr(le, "litert_lm", SimpleNamespace(ThinkingConfig=_FakeThinkingConfig))
    eng = _FakeEngine([
        _FakeMsg([], channels={"thought": "Wait, 2+2=4."}),
        {"content": [{"text": "La respuesta es 4."}]},
        {"content": [], "finish_reason": "stop"},
    ])
    p = LiteRTEmbeddedProvider(
        reasoning_config={"reasoning": {"thinking": "on", "thinking_token_budget": 256}}
    )
    p._engine = eng
    p._loaded_model_id = "reasoning"

    out = _drain(p, _req("reasoning"))
    assert eng.last_kwargs["thinking_config"].enable_thinking is True
    assert eng.last_kwargs["thinking_config"].thinking_token_budget == 256
    assert eng.last_kwargs["filter_channel_content_from_kv_cache"] is True
    assert "".join(c.reasoning_text for c in out) == "Wait, 2+2=4."
    assert "".join(c.text for c in out) == "La respuesta es 4."
    assert "Wait" not in "".join(c.text for c in out)
    # Thought-only chunk does not consume content tokens_generated count
    assert out[-1].tokens_generated == 1
    assert out[-1].finish_reason == "stop"
