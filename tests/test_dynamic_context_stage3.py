"""Focused tests for Dynamic Context Orchestrator Stage 3 (Conditional Activation)."""

import time
from unittest.mock import MagicMock, patch

import pytest

from runtime.coordinator.manager import PureCoordinator, _is_trivial_turn
from runtime.coordinator.models import ContinuityDecision, RuntimeContract


def _contract(msg: str, model_id: str = "chat"):
    return RuntimeContract(
        request_id="req-s3",
        session_id="s-stage3",
        model_id=model_id,
        user_message=msg,
        timestamp=time.time(),
    )


def _mock_db():
    db = MagicMock()
    db.query.return_value.filter_by.return_value.all.return_value = []
    db.query.return_value.filter_by.return_value.first.return_value = None
    db.query.return_value.filter_by.return_value.count.return_value = 0
    db.query.return_value.filter.return_value.first.return_value = None
    return db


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


@pytest.mark.parametrize("greeting", ["Hola", "¡Hola!", "Gracias.", "ok", "buenos días", "hello", "bye!"])
def test_trivial_turn_skips_rag_graph_and_memory(greeting):
    rag = MagicMock()
    mem = MagicMock()
    graph = MagicMock()
    coord = PureCoordinator()

    manifest = _assemble(
        coord,
        db=_mock_db(),
        contract=_contract(greeting),
        rag_service=rag,
        memory_service=mem,
        enable_rag=True,
        graph_provider=graph,
        input_token_budget=1024,
    )
    mem.format_prompt_block.assert_not_called()
    rag.build_context.assert_not_called()
    graph.is_available.assert_not_called()
    graph.query.assert_not_called()
    assert manifest.graph_activation_reason == "Skipped: trivial turn"


@pytest.mark.parametrize("query", [
    "Analiza los requisitos del documento PDF de arquitectura",
    "¿Qué relación existe entre Cliente A y Proyecto Alfa?",
    "Resume lo que acordamos sobre la base de datos",
])
def test_substantive_query_not_skipped(query):
    assert _is_trivial_turn(query) is False
    rag = MagicMock()
    rag.build_context.return_value = "Doc snippet"
    mem = MagicMock()
    mem.format_prompt_block.return_value = ""
    coord = PureCoordinator()

    _assemble(
        coord,
        db=_mock_db(),
        contract=_contract(query),
        rag_service=rag,
        memory_service=mem,
        enable_rag=True,
        input_token_budget=1024,
    )
    mem.format_prompt_block.assert_called_once()
    rag.build_context.assert_called_once()
