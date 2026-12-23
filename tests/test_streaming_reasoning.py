"""Unit tests for Fase 2.2: SSE reasoning_visibility modes (off / trace / stream) and privacy."""

import asyncio
import json
import logging

from api.streaming import stream_inference_results
from providers.base import InferenceResult


async def _fake_stream():
    yield InferenceResult(text="", reasoning_text="SECRET THOUGHT 123", model_id="chat")
    yield InferenceResult(text="Hola ", reasoning_text="", model_id="chat")
    yield InferenceResult(text="mundo", reasoning_text="", model_id="chat")
    yield InferenceResult(text="", finish_reason="stop", model_id="chat")


def _collect(mode):
    async def _run():
        return [s async for s in stream_inference_results(_fake_stream(), "chat", "cid-1", reasoning_visibility=mode)]
    return asyncio.run(_run())


def test_mode_off_drops_reasoning_and_keeps_legacy_schema():
    events = _collect("off")
    payloads = [json.loads(e[6:].strip()) for e in events if e.startswith("data: {")]
    assert len(payloads) == 3  # Hola , mundo, terminal stop
    for p in payloads:
        delta = p["choices"][0]["delta"]
        assert "reasoning_content" not in delta
    assert "".join(p["choices"][0]["delta"].get("content") or "" for p in payloads) == "Hola mundo"
    assert payloads[-1]["choices"][0]["finish_reason"] == "stop"


def test_mode_trace_logs_hash_only_never_text(caplog):
    with caplog.at_level(logging.INFO):
        events = _collect("trace")
    payloads = [json.loads(e[6:].strip()) for e in events if e.startswith("data: {")]
    assert len(payloads) == 3
    for p in payloads:
        assert "reasoning_content" not in p["choices"][0]["delta"]
    log_text = "\n".join(caplog.messages)
    assert "[REASONING-TRACE]" in log_text
    assert "chars=18" in log_text
    assert "SECRET THOUGHT" not in log_text


def test_mode_stream_separates_reasoning_content_from_content():
    events = _collect("stream")
    payloads = [json.loads(e[6:].strip()) for e in events if e.startswith("data: {")]
    assert len(payloads) == 4  # reasoning chunk + Hola + mundo + stop
    r_delta = payloads[0]["choices"][0]["delta"]
    assert r_delta["reasoning_content"] == "SECRET THOUGHT 123"
    assert "content" not in r_delta
    content_joined = "".join(p["choices"][0]["delta"].get("content") or "" for p in payloads)
    assert content_joined == "Hola mundo"
    assert "SECRET THOUGHT" not in content_joined
    assert payloads[-1]["choices"][0]["finish_reason"] == "stop"
