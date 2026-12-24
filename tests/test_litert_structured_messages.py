from unittest.mock import MagicMock, patch

import pytest

from providers.base import InferenceRequest
from providers.litert_embedded import LiteRTEmbeddedProvider


def _make_provider():
    p = LiteRTEmbeddedProvider(models_dir="models")
    p._available = True
    p._loaded_model_id = "chat"
    fake_conv = MagicMock()
    fake_conv.__enter__ = MagicMock(return_value=fake_conv)
    fake_conv.__exit__ = MagicMock(return_value=False)
    fake_conv.send_message.return_value = "Proyecto Alfa"
    fake_conv.send_message_stream.return_value = iter(["Proyecto Alfa"])
    fake_engine = MagicMock()
    fake_engine.create_conversation.return_value = fake_conv
    p._engine = fake_engine
    return p, fake_engine, fake_conv


@pytest.mark.asyncio
async def test_generate_prefers_structured_messages_and_preserves_system_once():
    p, fake_engine, fake_conv = _make_provider()
    req = InferenceRequest(
        prompt="IGNORED LEGACY PROMPT",
        model_id="chat",
        system_prompt="You are AS-Core.",
        messages=[
            {"role": "user", "content": "Mi proyecto se llama Proyecto Alfa"},
            {"role": "assistant", "content": "Entendido."},
            {"role": "user", "content": "¿Cómo se llama mi proyecto?"},
        ],
        request_id="req_4a_1",
    )
    with patch.object(p, "_parse_prompt_to_messages", wraps=p._parse_prompt_to_messages) as spy:
        res = await p.generate(req)
        assert spy.call_count == 0

    assert res.text == "Proyecto Alfa"
    passed_history = fake_engine.create_conversation.call_args.kwargs["messages"]
    assert passed_history == [
        {"role": "system", "content": "You are AS-Core."},
        {"role": "user", "content": "Mi proyecto se llama Proyecto Alfa"},
        {"role": "assistant", "content": "Entendido."},
    ]
    fake_conv.send_message.assert_called_once_with("¿Cómo se llama mi proyecto?")


@pytest.mark.asyncio
async def test_generate_stream_prefers_structured_messages():
    p, fake_engine, fake_conv = _make_provider()
    req = InferenceRequest(
        prompt="IGNORED LEGACY PROMPT",
        model_id="chat",
        system_prompt="Sys",
        messages=[
            {"role": "system", "content": "Sys override"},
            {"role": "user", "content": "Hola"},
        ],
        request_id="req_4a_2",
    )
    chunks = [c async for c in p.generate_stream(req)]
    assert any("Proyecto Alfa" in c.text for c in chunks)
    passed_history = fake_engine.create_conversation.call_args.kwargs["messages"]
    # System prompt NOT duplicated when already present in request.messages
    assert passed_history == [{"role": "system", "content": "Sys override"}]


@pytest.mark.asyncio
async def test_legacy_fallback_when_messages_absent():
    p, fake_engine, _ = _make_provider()
    req = InferenceRequest(
        prompt="User: Hola\n\nAssistant: Hola!\n\nUser: Adiós\n\nAssistant:",
        model_id="chat",
        system_prompt="Sys",
        messages=None,
        request_id="req_4a_3",
    )
    with patch.object(p, "_parse_prompt_to_messages", wraps=p._parse_prompt_to_messages) as spy:
        await p.generate(req)
        assert spy.call_count == 1
    passed_history = fake_engine.create_conversation.call_args.kwargs["messages"]
    assert passed_history[0] == {"role": "system", "content": "Sys"}
    assert passed_history[1] == {"role": "user", "content": "Hola"}
