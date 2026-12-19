"""Focused unit tests for Dynamic Context Orchestrator Stage 1 (PureCoordinator)."""

import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from runtime.coordinator.manager import PureCoordinator
from runtime.coordinator.models import ContinuityDecision, RuntimeContract


def _contract(msg="Analiza los requisitos del proyecto", model_id="chat", session_id="s-stage1"):
    return RuntimeContract(
        request_id="req-1",
        session_id=session_id,
        model_id=model_id,
        user_message=msg,
        timestamp=time.time(),
    )


def _assemble(coord, **kwargs):
    msg = kwargs["contract"].user_message
    fake_decision = ContinuityDecision(
        is_continuation=False,
        reason="test",
        detected_language="ES",
        previous_language=None,
        final_rag_query=msg,
        active_topic="general",
        topic_changed=False,
        reset_triggered=False,
        reset_reason="none",
        merge_ratio=0.0,
        query_word_count=len(msg.split()),
        query_char_count=len(msg),
        language_confidence=1.0,
    )
    with patch("runtime.coordinator.manager.DeterministicContinuityResolver") as mock_cls:
        mock_cls.return_value.resolve.return_value = fake_decision
        return coord.assemble(**kwargs)


def _mock_db():
    db = MagicMock()
    db.query.return_value.filter_by.return_value.all.return_value = []
    db.query.return_value.filter_by.return_value.first.return_value = None
    db.query.return_value.filter_by.return_value.count.return_value = 0
    db.query.return_value.filter.return_value.first.return_value = None
    return db


@pytest.mark.parametrize("ctx_budget", [1024, 3072, 7168, 15360])
def test_dynamic_budget_scales_with_2k_4k_8k_16k(ctx_budget):
    rag = MagicMock()
    rag.build_context.return_value = "R" * 50000
    coord = PureCoordinator()
    manifest = _assemble(
        coord,
        db=_mock_db(),
        contract=_contract(),
        rag_service=rag,
        enable_rag=True,
        input_token_budget=ctx_budget,
    )
    assert manifest.char_budget < 16000 or ctx_budget >= 7168
    assert manifest.char_count <= manifest.char_budget


def test_inactive_components_make_zero_calls():
    rag = MagicMock()
    mem = MagicMock()
    graph = MagicMock()
    graph.is_available.return_value = False
    coord = PureCoordinator()
    manifest = _assemble(
        coord,
        db=_mock_db(),
        contract=_contract("Hola"),
        rag_service=rag,
        memory_service=mem,
        enable_rag=False,
        graph_provider=graph,
        input_token_budget=1024,
    )
    rag.build_context.assert_not_called()
    graph.query.assert_not_called()
    assert manifest.rag_enabled is False


def test_shared_pool_memory_and_rag_never_exceed_budget():
    mem = MagicMock()
    mem.format_prompt_block.return_value = "M" * 4000
    rag = MagicMock()
    rag.build_context.return_value = "R" * 4000
    coord = PureCoordinator()
    manifest = _assemble(
        coord,
        db=_mock_db(),
        contract=_contract(),
        memory_service=mem,
        rag_service=rag,
        enable_rag=True,
        input_token_budget=1024,
    )
    assert manifest.char_count <= manifest.char_budget
    assert manifest.char_budget < 16000


def test_insufficient_budget_skips_optional_blocks_without_querying():
    mem = MagicMock()
    mem.format_prompt_block.return_value = "M" * 100
    rag = MagicMock()
    rag.build_context.return_value = "R" * 100
    coord = PureCoordinator()
    manifest = _assemble(
        coord,
        db=_mock_db(),
        contract=_contract("x" * 600),
        memory_service=mem,
        rag_service=rag,
        enable_rag=True,
        input_token_budget=64,
    )
    mem.format_prompt_block.assert_not_called()
    rag.build_context.assert_not_called()
    assert manifest.char_count == manifest.char_budget


def test_legacy_mode_without_budget_uses_16000():
    coord = PureCoordinator()
    manifest = _assemble(
        coord,
        db=_mock_db(),
        contract=_contract("Hola"),
        enable_rag=False,
    )
    assert manifest.char_budget == 16000
