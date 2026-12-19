from runtime.coordinator.context_budget import ContextBudgetManager


def test_short_conversation_fits_untouched():
    mgr = ContextBudgetManager()
    msgs = [
        {"role": "user", "content": "Mi proyecto se llama Proyecto Alfa"},
        {"role": "assistant", "content": "Entendido."},
        {"role": "user", "content": "Como se llama?"},
    ]
    res = mgr.allocate(effective_context_budget=2048, reserved_output_tokens=256, system_prompt="You are AS-Core.", messages=msgs)
    assert res.fits is True
    assert res.dropped_turns == 0
    assert res.messages == msgs
    assert res.estimated_input_tokens + res.reserved_output_tokens <= res.effective_context_budget


def test_long_history_drops_oldest_and_preserves_current():
    mgr = ContextBudgetManager()
    msgs = [
        {"role": "user", "content": "turn1 " * 400},
        {"role": "assistant", "content": "reply1 " * 400},
        {"role": "user", "content": "turn2 " * 200},
        {"role": "assistant", "content": "reply2 " * 200},
        {"role": "user", "content": "Resume los ultimos puntos."},
    ]
    res = mgr.allocate(effective_context_budget=1024, reserved_output_tokens=128, system_prompt="Sys", messages=msgs)
    assert res.fits is True
    assert res.dropped_turns > 0
    assert res.messages[-1]["content"] == "Resume los ultimos puntos."
    assert res.estimated_input_tokens + res.reserved_output_tokens <= 1024


def test_current_message_overflow_returns_fits_false():
    mgr = ContextBudgetManager()
    msgs = [{"role": "user", "content": "x" * 10000}]
    res = mgr.allocate(effective_context_budget=512, reserved_output_tokens=128, system_prompt="Sys", messages=msgs)
    assert res.fits is False
    assert "exceeds" in res.reason


def test_no_orphaned_assistant_at_start_after_trim():
    mgr = ContextBudgetManager()
    msgs = [
        {"role": "user", "content": "u1 " * 120},
        {"role": "assistant", "content": "a1 short"},
        {"role": "user", "content": "u2 " * 20},
        {"role": "assistant", "content": "a2 short"},
        {"role": "user", "content": "final question"},
    ]
    # Budget allows u2 + a2 + final + a1, but NOT u1 -> a1 must also be dropped!
    res = mgr.allocate(effective_context_budget=150, reserved_output_tokens=64, system_prompt="Sys", messages=msgs)
    assert res.fits is True
    assert res.messages[0]["role"] == "user"
    assert res.messages[-1]["content"] == "final question"
    assert res.dropped_turns >= 2


def test_empty_history_and_no_input_mutation():
    mgr = ContextBudgetManager()
    original = [{"role": "user", "content": "hola"}]
    snapshot = [dict(m) for m in original]
    res = mgr.allocate(effective_context_budget=512, reserved_output_tokens=64, system_prompt="Sys", messages=original)
    assert res.fits is True
    assert res.messages == snapshot
    assert original == snapshot
