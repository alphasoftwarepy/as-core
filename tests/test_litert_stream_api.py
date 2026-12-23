"""Unit tests for Fase 1.3: LiteRTEmbeddedProvider uses send_message_stream (not deprecated send_message_async)."""

import asyncio
import threading
import warnings
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from providers.base import InferenceRequest
from providers.litert_embedded import LiteRTEmbeddedProvider


class _FakeConv:
    def __init__(self, chunks, on_cancel=None, wait_after_chunk=None):
        self._chunks = chunks
        self._on_cancel = on_cancel
        self._wait_after_chunk = wait_after_chunk
        self._cancel_event = threading.Event()
        self.stream_called = False
        self.async_called = False
        self.cancelled = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def send_message_stream(self, query):
        self.stream_called = True
        for idx, ch in enumerate(self._chunks, start=1):
            if self._cancel_event.is_set():
                return
            yield ch
            if self._wait_after_chunk is not None and idx == self._wait_after_chunk:
                self._cancel_event.wait(timeout=1.0)

    def send_message_async(self, query):
        self.async_called = True
        warnings.warn(
            "send_message_async is deprecated, use send_message_stream instead.",
            DeprecationWarning,
        )
        yield from self._chunks

    def cancel_process(self):
        self.cancelled = True
        self._cancel_event.set()
        if self._on_cancel:
            self._on_cancel()


class _FakeEngine:
    def __init__(self, conv):
        self._conv = conv

    def create_conversation(self, **kwargs):
        return self._conv


def _collect_stream(provider, req):
    async def _run():
        out = []
        async for item in provider.generate_stream(req):
            out.append(item)
        return out

    return asyncio.run(_run())


def test_uses_send_message_stream_and_handles_empty_final_message():
    # Two text chunks followed by an empty terminal Message (finish_reason only)
    conv = _FakeConv([
        {"content": [{"text": "Hola "}]},
        {"content": [{"text": "mundo"}]},
        {"content": [], "finish_reason": "stop"},
    ])
    provider = LiteRTEmbeddedProvider()
    provider._engine = _FakeEngine(conv)
    provider._loaded_model_id = "chat"

    req = InferenceRequest(
        request_id="req-1",
        model_id="chat",
        prompt="saluda",
        messages=[{"role": "user", "content": "saluda"}],
        max_tokens=10,
    )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", DeprecationWarning)
        results = _collect_stream(provider, req)

    assert conv.stream_called is True
    assert conv.async_called is False
    assert [w for w in caught if issubclass(w.category, DeprecationWarning)] == []
    assert [r.text for r in results[:-1]] == ["Hola ", "mundo"]
    assert results[-1].text == ""
    assert results[-1].finish_reason == "stop"
    assert results[-1].tokens_generated == 2


def test_max_tokens_triggers_cancel_with_length_finish_reason():
    conv = _FakeConv([
        {"content": [{"text": "a"}]},
        {"content": [{"text": "b"}]},
        {"content": [{"text": "c"}]},
    ], wait_after_chunk=2)
    provider = LiteRTEmbeddedProvider()
    provider._engine = _FakeEngine(conv)
    provider._loaded_model_id = "chat"

    req = InferenceRequest(
        request_id="req-2",
        model_id="chat",
        prompt="abc",
        messages=[{"role": "user", "content": "abc"}],
        max_tokens=2,
    )

    results = _collect_stream(provider, req)

    assert conv.stream_called is True
    assert conv.cancelled is True
    assert [r.text for r in results[:-1]] == ["a", "b"]
    assert results[-1].finish_reason == "length"
    assert results[-1].tokens_generated == 2
