"""Contract tests for max_tokens_source (Hardening Validation 4E.3)."""

from pathlib import Path

import pytest

from api.models import ChatCompletionRequest, ChatMessage
from runtime.coordinator.context_budget import ContextBudgetManager


def _make_req(max_tokens: int, source=None, stream: bool = False):
    return ChatCompletionRequest(
        model="chat",
        messages=[ChatMessage(role="user", content="hola")],
        max_tokens=max_tokens,
        max_tokens_source=source,
        stream=stream,
    )


def test_explicit_256_accepted_unchanged():
    req = _make_req(256, source="explicit")
    res = ContextBudgetManager().allocate(2048, req.max_tokens, "Sys", [{"role": "user", "content": "hola"}])
    assert req.max_tokens_source == "explicit"
    assert res.fits is True
    assert res.reserved_output_tokens == 256


def test_explicit_1024_accepted_unchanged():
    req = _make_req(1024, source="explicit")
    res = ContextBudgetManager().allocate(2048, req.max_tokens, "Sys", [{"role": "user", "content": "hola"}])
    assert res.fits is True
    assert res.reserved_output_tokens == 1024


def test_explicit_1800_exceeds_safe_output_limit_2048():
    req = _make_req(1800, source="explicit")
    effective_ctx = 2048
    max_safe_output = max(1, effective_ctx // 2)
    assert req.max_tokens_source == "explicit"
    assert req.max_tokens > max_safe_output


def test_preset_4096_safely_clamped_to_1024():
    req = _make_req(4096, source="preset")
    res = ContextBudgetManager().allocate(2048, req.max_tokens, "Sys", [{"role": "user", "content": "hola"}])
    assert res.fits is True
    assert res.reserved_output_tokens == 1024
    assert res.effective_context_budget - res.reserved_output_tokens == 1024


def test_legacy_none_4096_safely_clamped_to_1024():
    req = _make_req(4096, source=None)
    res = ContextBudgetManager().allocate(2048, req.max_tokens, "Sys", [{"role": "user", "content": "hola"}])
    assert req.max_tokens_source is None
    assert res.fits is True
    assert res.reserved_output_tokens == 1024


def test_uix_app_js_sends_and_toggles_max_tokens_source():
    js = Path("ui/app.js").read_text(encoding="utf-8")
    assert "max_tokens_source: state.maxTokensSource || 'preset'" in js
    assert "state.maxTokensSource = 'preset';" in js
    assert "state.maxTokensSource = 'explicit';" in js
    assert "addEventListener('input'" in js
