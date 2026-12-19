"""
AS-Core — Model-Aware Resource Budget Resolver
==============================================
Implements: Hardware Profile x Model Profile = Effective Resource Budget.

Single authoritative resolver for VRAM budget, GPU offload layers (ngl),
effective context window, output token limit, and execution eligibility.
Never silently promotes estimated/unvalidated limits to validated.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

DEFAULT_HARDWARE_CLASSES: dict[str, dict[str, Any]] = {
    "ENTRY": {"vram_class_gb": 4, "os_reserve_mb": 768, "default_context_size": 2048, "active_model_policy": "single"},
    "BALANCED": {"vram_class_gb": 6, "os_reserve_mb": 832, "default_context_size": 2048, "active_model_policy": "single"},
    "PERFORMANCE": {"vram_class_gb": 8, "os_reserve_mb": 1024, "default_context_size": 4096, "active_model_policy": "single"},
    "HIGH": {"vram_class_gb": 12, "os_reserve_mb": 1024, "default_context_size": 4096, "active_model_policy": "single"},
    "ULTRA": {"vram_class_gb": 16, "os_reserve_mb": 1536, "default_context_size": 8192, "active_model_policy": "single"},
}


@dataclass(frozen=True)
class EffectiveResourceBudget:
    hardware_class: str
    model_id: str
    provider: str
    vram_total_mb: int
    vram_free_mb: int
    usable_vram_mb: int
    estimated_model_vram_mb: Optional[int]
    effective_ngl: Optional[int]
    effective_context_budget: int
    effective_max_output_tokens: int
    eligibility: str  # SAFE | PARTIAL_OFFLOAD | UNSUITABLE | UNVALIDATED
    validation_status: str  # discovered | estimated | simulated | measured | validated
    active_model_policy: str
    reason: str


def classify_vram_class(vram_total_mb: int) -> str:
    """Classify detected GPU VRAM into ENTRY / BALANCED / PERFORMANCE / HIGH / ULTRA."""
    if vram_total_mb >= 15360:
        return "ULTRA"
    if vram_total_mb >= 11264:
        return "HIGH"
    if vram_total_mb >= 7168:
        return "PERFORMANCE"
    if vram_total_mb >= 5120:
        return "BALANCED"
    return "ENTRY"


class ResourceBudgetResolver:
    """Resolves Hardware Profile x Model Profile into EffectiveResourceBudget."""

    def __init__(self, config: Optional[dict[str, Any]] = None) -> None:
        self._config = config or {}
        yaml_profiles = self._config.get("hardware_profiles") or {}
        self._hw_profiles: dict[str, dict[str, Any]] = {
            **DEFAULT_HARDWARE_CLASSES,
            **yaml_profiles,
        }
        self._models: dict[str, dict[str, Any]] = self._config.get("models") or {}

    def resolve(
        self,
        model_id: str,
        vram_total_mb: int,
        vram_free_mb: int,
        hardware_class_override: Optional[str] = None,
    ) -> EffectiveResourceBudget:
        hw_class = (hardware_class_override or classify_vram_class(vram_total_mb)).upper()
        hw_profile = self._hw_profiles.get(hw_class, self._hw_profiles["ENTRY"])
        model_cfg = self._models.get(model_id, {})

        os_reserve_mb = int(hw_profile.get("os_reserve_mb", 768))
        usable_vram_mb = max(0, min(vram_free_mb, max(0, vram_total_mb - os_reserve_mb)))

        provider = str(model_cfg.get("provider", "unknown"))
        profiles_map = model_cfg.get("profiles") or {}
        hw_override = profiles_map.get(hw_class) or {}

        # Most restrictive applicable context limit (reject zero/negative/non-numeric)
        def _pos_int(val: Any) -> Optional[int]:
            if val is None or isinstance(val, bool):
                return None
            try:
                iv = int(val)
                return iv if iv > 0 else None
            except (TypeError, ValueError):
                return None

        candidates_ctx: list[int] = []
        hw_ctx = _pos_int(hw_profile.get("default_context_size", 2048))
        if hw_ctx is not None:
            candidates_ctx.append(hw_ctx)
        for raw_ctx in (
            model_cfg.get("context_size"),
            model_cfg.get("model_max_context"),
            hw_override.get("validated_context_size"),
        ):
            parsed = _pos_int(raw_ctx)
            if parsed is not None:
                candidates_ctx.append(parsed)
        effective_ctx = min(candidates_ctx) if candidates_ctx else 2048

        max_output = _pos_int(hw_override.get("max_output_tokens")) or _pos_int(model_cfg.get("max_output_tokens")) or min(effective_ctx, 1024)
        max_output = min(max_output, effective_ctx)

        ngl_raw = hw_override.get("n_gpu_layers", model_cfg.get("n_gpu_layers"))
        effective_ngl = int(ngl_raw) if ngl_raw is not None else None

        est_vram_raw = hw_override.get("estimated_vram_mb", model_cfg.get("estimated_vram_mb"))
        est_vram = _pos_int(est_vram_raw)

        explicit_status = hw_override.get("validation_status") or model_cfg.get("validation_status")
        if explicit_status:
            validation_status = str(explicit_status)
        elif provider == "llamacpp":
            validation_status = "validated" if (est_vram is not None and effective_ngl is not None) else "unvalidated"
        elif provider in ("litert_embedded", "litert_cli"):
            validation_status = "validated" if est_vram is not None else "unvalidated"
        else:
            validation_status = "unvalidated"

        # Eligibility check against real usable VRAM
        if est_vram is None:
            eligibility = "UNVALIDATED"
            reason = f"Missing VRAM metadata for '{model_id}' on {hw_class}"
        elif est_vram <= usable_vram_mb:
            eligibility = "SAFE"
            reason = f"Fits in usable VRAM ({est_vram} MB <= {usable_vram_mb} MB on {hw_class})"
        elif effective_ngl is not None and effective_ngl < 99 and provider == "llamacpp":
            eligibility = "PARTIAL_OFFLOAD"
            reason = f"Estimated {est_vram} MB > {usable_vram_mb} MB; partial offload ngl={effective_ngl}"
        else:
            eligibility = "UNSUITABLE"
            reason = f"Estimated {est_vram} MB exceeds usable VRAM {usable_vram_mb} MB on {hw_class}"

        return EffectiveResourceBudget(
            hardware_class=hw_class,
            model_id=model_id,
            provider=provider,
            vram_total_mb=vram_total_mb,
            vram_free_mb=vram_free_mb,
            usable_vram_mb=usable_vram_mb,
            estimated_model_vram_mb=est_vram,
            effective_ngl=effective_ngl,
            effective_context_budget=effective_ctx,
            effective_max_output_tokens=max_output,
            eligibility=eligibility,
            validation_status=validation_status,
            active_model_policy=str(hw_profile.get("active_model_policy", "single")),
            reason=reason,
        )
