"""
AS-Core — Centralized Context Budget Manager
============================================
Single authoritative contract enforcing:
    input_tokens + reserved_output_tokens <= effective_context_budget

Preserves system instructions and current user message.
Trims oldest conversation turns before dropping current content.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Optional


def conservative_estimate_tokens(text: str) -> int:
    """Conservative fallback token estimator (chars/3 + overhead per message)."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 3.0))


@dataclass(frozen=True)
class ContextBudgetResult:
    messages: list[dict[str, str]]
    system_prompt: str
    estimated_input_tokens: int
    reserved_output_tokens: int
    effective_context_budget: int
    dropped_turns: int
    fits: bool
    estimation_method: str  # "exact" | "conservative_chars"
    reason: str


class ContextBudgetManager:
    """Enforces unified token budget across system prompt, history, and output."""

    def __init__(self, token_counter: Optional[Callable[[str], int]] = None) -> None:
        self._counter = token_counter
        self._method = "exact" if token_counter is not None else "conservative_chars"

    def count_tokens(self, text: str) -> int:
        if self._counter is not None:
            return int(self._counter(text))
        return conservative_estimate_tokens(text)

    def count_messages(self, messages: list[dict[str, str]]) -> int:
        total = 0
        for m in messages:
            total += 4 + self.count_tokens(m.get("content", ""))
        return total

    def allocate(
        self,
        effective_context_budget: int,
        reserved_output_tokens: int,
        system_prompt: str,
        messages: list[dict[str, str]],
    ) -> ContextBudgetResult:
        """Fit structured messages into effective_context_budget without losing current user msg."""
        # Guarantee at least 50% of effective_context_budget remains available for input
        # so an oversized max_tokens request/preset cannot collapse input_budget (e.g. to 16 tok).
        max_safe_output = max(1, effective_context_budget // 2)
        safe_output = max(1, min(reserved_output_tokens, max_safe_output))
        input_budget = max(0, effective_context_budget - safe_output)

        sys_tokens = (4 + self.count_tokens(system_prompt)) if system_prompt else 0
        if not messages:
            fits = sys_tokens <= input_budget
            return ContextBudgetResult(
                messages=[],
                system_prompt=system_prompt,
                estimated_input_tokens=sys_tokens,
                reserved_output_tokens=safe_output,
                effective_context_budget=effective_context_budget,
                dropped_turns=0,
                fits=fits,
                estimation_method=self._method,
                reason="ok" if fits else "system_prompt exceeds input budget",
            )

        current_msg = messages[-1]
        history = list(messages[:-1])
        kept_history: list[dict[str, str]] = []
        used = sys_tokens + 4 + self.count_tokens(current_msg.get("content", ""))

        if used > input_budget:
            return ContextBudgetResult(
                messages=[current_msg],
                system_prompt=system_prompt,
                estimated_input_tokens=used,
                reserved_output_tokens=safe_output,
                effective_context_budget=effective_context_budget,
                dropped_turns=len(history),
                fits=False,
                estimation_method=self._method,
                reason=f"system_prompt + current message ({used} tok) exceeds input budget ({input_budget} tok)",
            )

        # Keep most recent history turns first (reverse walk), preserve chronological order
        # Separate any inline system messages so they are never dropped before older turns
        inline_systems = [dict(m) for m in history if m.get("role") == "system"]
        conv_history = [dict(m) for m in history if m.get("role") != "system"]
        sys_norm = system_prompt.strip() if system_prompt else ""
        skipped_duplicate_sys = False
        for sm in inline_systems:
            sm_content = sm.get("content", "")
            if not skipped_duplicate_sys and sys_norm and sm_content.strip() == sys_norm:
                skipped_duplicate_sys = True
                continue
            used += 4 + self.count_tokens(sm_content)

        if used > input_budget:
            return ContextBudgetResult(
                messages=inline_systems + [dict(current_msg)],
                system_prompt=system_prompt,
                estimated_input_tokens=used,
                reserved_output_tokens=safe_output,
                effective_context_budget=effective_context_budget,
                dropped_turns=len(conv_history),
                fits=False,
                estimation_method=self._method,
                reason=f"system_prompt + current message ({used} tok) exceeds input budget ({input_budget} tok)",
            )

        for msg in reversed(conv_history):
            cost = 4 + self.count_tokens(msg.get("content", ""))
            if used + cost <= input_budget:
                kept_history.append(msg)
                used += cost
            else:
                break
        kept_history.reverse()

        # Never leave an orphaned assistant message at the start of retained history
        while kept_history and kept_history[0].get("role") == "assistant":
            orphan = kept_history.pop(0)
            used -= 4 + self.count_tokens(orphan.get("content", ""))

        dropped = len(conv_history) - len(kept_history)

        final_msgs = inline_systems + kept_history + [dict(current_msg)]
        return ContextBudgetResult(
            messages=final_msgs,
            system_prompt=system_prompt,
            estimated_input_tokens=used,
            reserved_output_tokens=safe_output,
            effective_context_budget=effective_context_budget,
            dropped_turns=dropped,
            fits=True,
            estimation_method=self._method,
            reason="ok" if dropped == 0 else f"dropped {dropped} oldest turn(s) to fit budget",
        )
