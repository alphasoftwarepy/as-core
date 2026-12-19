import io
import json
import urllib.error
from unittest.mock import AsyncMock, patch

import pytest

from providers.base import InferenceRequest
from providers.llamacpp_provider import LlamaCppProvider


def test_classify_http_context_overflow():
    body = json.dumps({
        "error": {
            "code": 400,
            "message": "request (4414 tokens) exceeds the available context size (2048 tokens)",
            "type": "exceed_context_size_error",
        }
    }).encode("utf-8")
    err = urllib.error.HTTPError("http://127.0.0.1:8766/v1/chat/completions", 400, "Bad Request", {}, io.BytesIO(body))
    kind, msg, detail = LlamaCppProvider._classify_stream_error(err)
    assert kind == "context_overflow"
    assert "context limit" in msg.lower()
    assert "4414" in detail


def test_classify_connection_reset():
    err = ConnectionResetError("[WinError 10054] Connection reset by peer")
    kind, msg, _ = LlamaCppProvider._classify_stream_error(err)
    assert kind == "connection_reset"
    assert "interrupted" in msg.lower()


def test_classify_timeout():
    err = TimeoutError("timed out")
    kind, msg, _ = LlamaCppProvider._classify_stream_error(err)
    assert kind == "timeout"
    assert "timed out" in msg.lower()


@pytest.mark.asyncio
async def test_stream_worker_propagates_http_400_error():
    body = json.dumps({
        "error": {
            "code": 400,
            "message": "request (3000 tokens) exceeds the available context size (2048 tokens)",
            "type": "exceed_context_size_error",
        }
    }).encode("utf-8")
    err = urllib.error.HTTPError("http://127.0.0.1:8766/v1/chat/completions", 400, "Bad Request", {}, io.BytesIO(body))
    p = LlamaCppProvider()
    req = InferenceRequest(prompt="test", model_id="olmoe", request_id="req_test_400")

    with patch.object(p, "health_check", new=AsyncMock(return_value=True)), \
         patch("urllib.request.urlopen", side_effect=err):
        chunks = [c async for c in p.generate_stream(req)]

    assert len(chunks) == 1
    assert chunks[0].finish_reason == "error"
    assert "context limit" in chunks[0].text.lower()


@pytest.mark.asyncio
async def test_stream_worker_emits_empty_terminal_stop():
    sse_lines = [
        b'data: {"choices":[{"delta":{"content":"Hi"},"finish_reason":null}]}\n',
        b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n',
        b'data: [DONE]\n',
    ]

    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self): return iter(sse_lines)

    p = LlamaCppProvider()
    req = InferenceRequest(prompt="hi", model_id="olmoe", request_id="req_test_stop")
    with patch.object(p, "health_check", new=AsyncMock(return_value=True)), \
         patch("urllib.request.urlopen", return_value=FakeResp()):
        chunks = [c async for c in p.generate_stream(req)]

    assert len(chunks) == 2
    assert chunks[0].text == "Hi"
    assert chunks[1].text == ""
    assert chunks[1].finish_reason == "stop"
