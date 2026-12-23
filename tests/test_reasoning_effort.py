"""Unit tests for Fase B: independent reasoning_effort (NORMAL | HIGH) contract."""

from unittest.mock import MagicMock

from api.models import ChatCompletionRequest
from providers.base import InferenceRequest
from runtime.coordinator.manager import PureCoordinator
from runtime.coordinator.models import RuntimeContract, SessionSnapshot
from runtime.coordinator.profiles import PROFILE_BALANCED, PROFILE_CODE, PROFILE_CREATIVE, PROFILE_REASONING, PROFILE_TO_PRESET
from runtime.coordinator.prompts import REASONING_PROMPTS, resolve_root_prompt


def _mock_db():
    db = MagicMock()
    db.query.return_value.filter_by.return_value.all.return_value = []
    db.query.return_value.filter_by.return_value.first.return_value = None
    db.query.return_value.filter_by.return_value.count.return_value = 0
    return db


def _contract(profile, effort="NORMAL", msg="Explica el cálculo de margen."):
    return RuntimeContract(
        request_id="req-eff",
        session_id="sess-eff",
        model_id="chat",
        user_message=msg,
        timestamp=0.0,
        profile=profile,
        reasoning_effort=effort,
        snapshot=SessionSnapshot(session_id="sess-eff", turn_number=1),
    )


def test_request_defaults_to_normal_effort():
    req = ChatCompletionRequest(messages=[{"role": "user", "content": "hola"}])
    assert req.reasoning_effort == "NORMAL"
    assert req.profile == "AUTO"


def test_all_profile_effort_combinations_preserve_preset_and_inject_once():
    db = _mock_db()
    for prof in (PROFILE_BALANCED, PROFILE_CODE, PROFILE_CREATIVE):
        m_norm = PureCoordinator().assemble(db=db, contract=_contract(prof, "NORMAL"), enable_rag=False)
        assert m_norm.reasoning_effort == "NORMAL"
        assert REASONING_PROMPTS["ES"] not in m_norm.system_prompt_snapshot

        m_high = PureCoordinator().assemble(db=db, contract=_contract(prof, "HIGH"), enable_rag=False)
        assert m_high.reasoning_effort == "HIGH"
        assert m_high.resolved_profile == prof
        assert m_high.system_prompt_snapshot.count(REASONING_PROMPTS["ES"]) == 1
        fam = "SOFTWARE_PROMPT" if prof == PROFILE_CODE else None
        assert m_high.system_prompt_snapshot.startswith(resolve_root_prompt("ES", fam))
        # HIGH does not hijack preset mapping
        assert PROFILE_TO_PRESET[PROFILE_CREATIVE] == "CREATIVE"
        assert PROFILE_TO_PRESET[PROFILE_BALANCED] == "BALANCED"
        assert PROFILE_TO_PRESET[PROFILE_CODE] == "PRECISE"


def test_reasoning_profile_remains_backward_compatible_without_duplication():
    db = _mock_db()
    m = PureCoordinator().assemble(db=db, contract=_contract(PROFILE_REASONING, "HIGH"), enable_rag=False)
    assert m.resolved_profile == PROFILE_REASONING
    assert m.system_prompt_snapshot.count(REASONING_PROMPTS["ES"]) == 1


def test_inference_request_accepts_reasoning_effort():
    ir = InferenceRequest(prompt="test", model_id="chat", reasoning_effort="HIGH")
    assert ir.reasoning_effort == "HIGH"
