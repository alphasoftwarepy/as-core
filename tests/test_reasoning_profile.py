"""Unit tests for Fase 3.1: explicit REASONING cognitive profile and additive REASONING_PROMPT."""

from types import SimpleNamespace
from unittest.mock import MagicMock

from runtime.coordinator.manager import PureCoordinator
from runtime.coordinator.models import RuntimeContract, SessionSnapshot
from runtime.coordinator.profiles import (
    PROFILE_BALANCED,
    PROFILE_CODE,
    PROFILE_CREATIVE,
    PROFILE_REASONING,
    PROFILE_TO_PRESET,
    resolve_cognitive_profile,
)
from runtime.coordinator.prompts import (
    REASONING_PROMPTS,
    resolve_reasoning_prompt,
    resolve_root_prompt,
)


def _make_contract(profile=None, model_id="chat", msg="¿Cuánto es el IVA en Paraguay?", manual_skill=None):
    return RuntimeContract(
        request_id="req-f3",
        session_id="sess-f3",
        model_id=model_id,
        user_message=msg,
        previous_user_message=None,
        manual_skill=manual_skill,
        timestamp=0.0,
        profile=profile,
        snapshot=SessionSnapshot(session_id="sess-f3", turn_number=1),
    )


class _FakeSkillService:
    def __init__(self, prompt="SKILL_BODY", family=None):
        self._prompt = prompt
        self._family = family

    def get_skill_manifest(self, skill_id):
        return SimpleNamespace(prompt_family=self._family, uses_capabilities=False)

    def get_skill_prompt(self, skill_id):
        return self._prompt


def test_reasoning_profile_maps_to_precise_and_is_explicit_only():
    assert PROFILE_TO_PRESET[PROFILE_REASONING] == "PRECISE"
    assert resolve_cognitive_profile(explicit_override=PROFILE_REASONING) == PROFILE_REASONING
    # Auto-detection must stay OFF: arithmetic/analysis text falls back to BALANCED
    assert resolve_cognitive_profile(explicit_override=None, user_message="Calcula 100 + 200") == PROFILE_BALANCED
    assert resolve_cognitive_profile(explicit_override="AUTO", user_message="Calcula 100 + 200") == PROFILE_BALANCED


def test_reasoning_profile_independent_of_physical_model_srmp():
    for mid in ("chat", "reasoning", "olmoe", "qwen3vl"):
        assert resolve_cognitive_profile(explicit_override=PROFILE_REASONING) == PROFILE_REASONING
        db = MagicMock()
        db.query.return_value.filter_by.return_value.all.return_value = []
        db.query.return_value.filter_by.return_value.first.return_value = None
        db.query.return_value.filter_by.return_value.count.return_value = 0
        manifest = PureCoordinator().assemble(
            db=db,
            contract=_make_contract(profile=PROFILE_REASONING, model_id=mid),
            enable_rag=False,
        )
        assert manifest.resolved_profile == PROFILE_REASONING


def test_balanced_prompt_is_byte_identical_without_reasoning_block():
    db = MagicMock()
    db.query.return_value.filter_by.return_value.all.return_value = []
    db.query.return_value.filter_by.return_value.first.return_value = None
    db.query.return_value.filter_by.return_value.count.return_value = 0

    for prof in (PROFILE_BALANCED, PROFILE_CREATIVE, PROFILE_CODE):
        manifest = PureCoordinator().assemble(
            db=db,
            contract=_make_contract(profile=prof, msg="Explica qué es un presupuesto."),
            enable_rag=False,
        )
        family = "SOFTWARE_PROMPT" if prof == PROFILE_CODE else None
        expected_root = resolve_root_prompt("ES", family)
        assert manifest.system_prompt_snapshot == expected_root
        assert REASONING_PROMPTS["ES"] not in manifest.system_prompt_snapshot
        assert REASONING_PROMPTS["EN"] not in manifest.system_prompt_snapshot


def test_reasoning_prompt_injected_once_between_root_and_skill_es_and_en():
    db = MagicMock()
    db.query.return_value.filter_by.return_value.all.return_value = []
    db.query.return_value.filter_by.return_value.first.return_value = None
    db.query.return_value.filter_by.return_value.count.return_value = 0

    skill_svc = _FakeSkillService(prompt="SKILL_MARKER_XYZ")
    # ES
    m_es = PureCoordinator().assemble(
        db=db,
        contract=_make_contract(profile=PROFILE_REASONING, msg="Calcula el total en guaraníes", manual_skill="business"),
        skill_service=skill_svc,
        enable_rag=False,
    )
    root_es = resolve_root_prompt("ES", None)
    reas_es = resolve_reasoning_prompt("ES")
    assert m_es.system_prompt_snapshot.startswith(f"{root_es}\n\n{reas_es}\n\nSKILL_MARKER_XYZ")
    assert m_es.system_prompt_snapshot.count(reas_es) == 1

    # EN
    m_en = PureCoordinator().assemble(
        db=db,
        contract=_make_contract(profile=PROFILE_REASONING, msg="Calculate the monthly total in dollars please", manual_skill="business"),
        skill_service=skill_svc,
        enable_rag=False,
    )
    root_en = resolve_root_prompt("EN", None)
    reas_en = resolve_reasoning_prompt("EN")
    assert m_en.system_prompt_snapshot.startswith(f"{root_en}\n\n{reas_en}\n\nSKILL_MARKER_XYZ")
    assert m_en.system_prompt_snapshot.count(reas_en) == 1
