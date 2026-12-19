"""Focused regression tests for Hardening Patch 4E (F-08 Context Budget Allocation Policy)."""

import pytest

from runtime.coordinator.context_budget import ContextBudgetManager


def _input_budget(res) -> int:
    return res.effective_context_budget - res.reserved_output_tokens


def test_ctx_2048_default_1024_splits_evenly():
    mgr = ContextBudgetManager()
    res = mgr.allocate(
        effective_context_budget=2048,
        reserved_output_tokens=1024,
        system_prompt="Sys",
        messages=[{"role": "user", "content": "hi"}],
    )
    assert res.fits is True
    assert res.reserved_output_tokens == 1024
    assert _input_budget(res) == 1024


@pytest.mark.parametrize("oversized", [2048, 4096, 5120])
def test_oversized_max_tokens_cannot_collapse_input_to_16(oversized):
    mgr = ContextBudgetManager()
    res = mgr.allocate(
        effective_context_budget=2048,
        reserved_output_tokens=oversized,
        system_prompt="Sys",
        messages=[{"role": "user", "content": "hola mundo"}],
    )
    assert res.fits is True
    assert res.reserved_output_tokens == 1024
    assert _input_budget(res) == 1024


def test_800_token_request_fits():
    mgr = ContextBudgetManager()
    # ~800 tokens = ~2400 chars
    res = mgr.allocate(
        effective_context_budget=2048,
        reserved_output_tokens=1024,
        system_prompt="Sys",
        messages=[{"role": "user", "content": "a" * 2300}],
    )
    assert res.fits is True
    assert _input_budget(res) == 1024


def test_1150_token_request_overflows_legitimately_against_1024():
    mgr = ContextBudgetManager()
    res = mgr.allocate(
        effective_context_budget=2048,
        reserved_output_tokens=4096,
        system_prompt="Sys",
        messages=[{"role": "user", "content": "a" * 3450}],
    )
    assert res.fits is False
    assert "input budget (1024 tok)" in res.reason


def test_2004_token_request_overflows():
    mgr = ContextBudgetManager()
    res = mgr.allocate(
        effective_context_budget=2048,
        reserved_output_tokens=1024,
        system_prompt="Sys",
        messages=[{"role": "user", "content": "a" * 6000}],
    )
    assert res.fits is False
    assert "input budget (1024 tok)" in res.reason


def test_explicit_smaller_max_tokens_preserved():
    mgr = ContextBudgetManager()
    res = mgr.allocate(
        effective_context_budget=2048,
        reserved_output_tokens=256,
        system_prompt="Sys",
        messages=[{"role": "user", "content": "hi"}],
    )
    assert res.fits is True
    assert res.reserved_output_tokens == 256
    assert _input_budget(res) == 1792


def test_model_max_output_tokens_512_respected():
    mgr = ContextBudgetManager()
    res = mgr.allocate(
        effective_context_budget=2048,
        reserved_output_tokens=512,
        system_prompt="Sys",
        messages=[{"role": "user", "content": "hi"}],
    )
    assert res.fits is True
    assert res.reserved_output_tokens == 512
    assert _input_budget(res) == 1536
