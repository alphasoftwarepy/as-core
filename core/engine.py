"""
AS Code — Engine Manager

Central orchestrator that sits between the API layer and providers.
The engine manager:
1. Owns the ProviderRegistry
2. Manages model lifecycle (lazy load, swap, unload)
3. Enforces hardware-adaptive policies
4. Delegates inference to the active provider

API/router/UI layers ONLY talk to the EngineManager.
They never touch providers directly.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import AsyncIterator, Optional


@dataclass(frozen=True)
class ExecutionSnapshot:
    """Immutable snapshot binding a request to its loaded model, provider, and context budget."""
    model_id: str
    physical_id: str
    provider_id: Optional[str]
    effective_context_budget: int
    ctx_source: str  # "resource_budget" | "model_config" | "default"

from core.hardware import (
    HardwareInfo,
    HardwareTier,
    detect_hardware,
    get_ram_available_mb,
    get_vram_free_mb,
)
from providers.base import (
    InferenceProvider,
    InferenceRequest,
    InferenceResult,
    ProviderStatus,
)
from providers.registry import ProviderRegistry

logger = logging.getLogger("as-code.core.engine")


class EngineBusyError(RuntimeError):
    """Raised when a model swap/transition is requested while an active generation is in progress."""
    pass


class EngineManager:
    """Central engine orchestrator.

    Responsibilities:
    - Hardware-adaptive inference policy
    - Model lifecycle management (lazy loading, timeout-based unloading)
    - VRAM/RAM-aware loading with anti-OOM protection
    - Provider delegation (all inference goes through active provider)

    The engine is the ONLY component that interacts with providers.
    """

    def __init__(
        self,
        provider_registry: ProviderRegistry,
        hardware_info: Optional[HardwareInfo] = None,
        max_vram_mb: int = 3200,
        model_unload_timeout: Optional[float] = None,
        model_absolute_lifetime: Optional[float] = None,
        anti_oom_threshold_mb: int = 500,
        runtime_mode: Optional[str] = None,
        resource_resolver: Optional[object] = None,
    ) -> None:
        self.registry = provider_registry
        self.hardware = hardware_info or detect_hardware()
        self._resource_resolver = resource_resolver
        self._last_resource_budget = None
        self._last_resource_budget_physical: Optional[str] = None

        # Runtime mode validation (Single-user first / multi-user reserved)
        if runtime_mode is None:
            try:
                from config.settings import get_settings
                self.runtime_mode = get_settings().runtime_mode or "single_user"
            except Exception:
                self.runtime_mode = "single_user"
        else:
            self.runtime_mode = runtime_mode

        if self.runtime_mode == "multi_user":
            raise RuntimeError(
                "Runtime mode 'multi_user' is RESERVED / NOT IMPLEMENTED in Phase 0. "
                "Only 'single_user' is supported."
            )
        elif self.runtime_mode != "single_user":
            raise ValueError(
                f"Unknown runtime_mode '{self.runtime_mode}'. Supported: 'single_user'."
            )

        # Hardware-adaptive settings
        self._max_vram_mb = max_vram_mb
        self._model_unload_timeout = model_unload_timeout
        self._model_absolute_lifetime = model_absolute_lifetime
        self._anti_oom_threshold_mb = anti_oom_threshold_mb

        # Model tracking
        self._model_configs: dict[str, dict] = {}  # model_id → config
        self._last_used: dict[str, float] = {}  # model_id → timestamp
        self._loaded_at: dict[str, float] = {}  # model_id → load timestamp
        self._active_model: Optional[str] = None
        self._active_physical_model: Optional[str] = None

        # Generation busy guard tracking (Single-User minimal protection)
        self._is_generating: bool = False
        self._generating_model: Optional[str] = None
        self._load_lock: asyncio.Lock = asyncio.Lock()

        # Background tasks
        self._unload_task: Optional[asyncio.Task] = None
        self._running = False

        # Apply hardware profile
        self._apply_hardware_profile()

    def _apply_hardware_profile(self) -> None:
        """Apply hardware-adaptive settings based on detected tier."""
        tier = self.hardware.tier

        if tier == HardwareTier.ULTRA_LIGHT:
            self._max_vram_mb = min(self._max_vram_mb, 1500)
            if self._model_unload_timeout is None:
                self._model_unload_timeout = 120.0
            if self._model_absolute_lifetime is None:
                self._model_absolute_lifetime = 1800.0
            self._anti_oom_threshold_mb = 300
            logger.info("Applied ultra-light hardware profile")

        elif tier == HardwareTier.BALANCED:
            self._max_vram_mb = min(
                self._max_vram_mb,
                int(self.hardware.gpu.vram_total_mb * 0.8)
            )
            if self._model_unload_timeout is None:
                self._model_unload_timeout = 300.0
            if self._model_absolute_lifetime is None:
                self._model_absolute_lifetime = 1800.0
            self._anti_oom_threshold_mb = 500
            logger.info("Applied balanced hardware profile")

        elif tier == HardwareTier.PERFORMANCE:
            self._max_vram_mb = int(self.hardware.gpu.vram_total_mb * 0.9)
            if self._model_unload_timeout is None:
                self._model_unload_timeout = 600.0
            if self._model_absolute_lifetime is None:
                self._model_absolute_lifetime = 3600.0
            self._anti_oom_threshold_mb = 1000
            logger.info("Applied performance hardware profile")

    # ── Lifecycle ──────────────────────────────────────────────

    async def start(self) -> None:
        """Start the engine manager and background tasks."""
        self._running = True
        self._unload_task = asyncio.create_task(self._unload_loop())
        logger.info(
            f"Engine started | {self.hardware.summary()} | "
            f"Max VRAM: {self._max_vram_mb}MB"
        )

    async def stop(self) -> None:
        """Stop the engine and shutdown all providers. Idempotent."""
        self._running = False
        if self._unload_task:
            self._unload_task.cancel()
            try:
                await self._unload_task
            except asyncio.CancelledError:
                pass
            self._unload_task = None
        await self.registry.shutdown_all()
        self._active_model = None
        self._active_physical_model = None
        self._is_generating = False
        self._generating_model = None
        logger.info("Engine stopped")

    # ── Model Registration ─────────────────────────────────────

    def register_model(
        self,
        model_id: str,
        model_path: str,
        model_type: str = "general",
        estimated_vram_mb: int = 1500,
        provider_id: Optional[str] = None,
        context_size: Optional[int] = None,
    ) -> None:
        """Register a model configuration.
        Does NOT load the model — loading is lazy."""
        entry = {
            "path": model_path,
            "type": model_type,
            "estimated_vram_mb": estimated_vram_mb,
            "provider_id": provider_id,
        }
        if context_size is not None:
            entry["context_size"] = context_size
        self._model_configs[model_id] = entry
        logger.info(f"Model registered: {model_id} (type={model_type})")

    def get_physical_identity(self, model_id: str) -> str:
        """Return canonical physical model identity: '{provider_id}::{canonical_path}'."""
        if model_id not in self._model_configs:
            return ""
        cfg = self._model_configs[model_id]
        p_id = cfg.get("provider_id") or (self.registry.active_provider_id or "default")
        raw_path = cfg.get("path", "")
        norm_path = os.path.realpath(os.path.normpath(raw_path)) if raw_path else ""
        return f"{p_id}::{norm_path}"

    # ── Inference ──────────────────────────────────────────────

    async def generate(self, request: InferenceRequest) -> InferenceResult:
        """Run inference (non-streaming). Handles model loading and BUSY protection."""
        if self._is_generating:
            logger.warning(
                f"[BUSY-GUARD] Request rejected: engine is currently generating with '{self._generating_model or self._active_model}'"
            )
            return InferenceResult(
                text=f"Engine BUSY: active inference in progress on '{self._generating_model or self._active_model}'",
                finish_reason="busy",
                model_id=request.model_id,
            )

        self._is_generating = True
        self._generating_model = request.model_id
        try:
            try:
                provider = await self._ensure_model_loaded(request.model_id)
            except EngineBusyError as e:
                logger.warning(f"[BUSY-GUARD] Request rejected: {e}")
                return InferenceResult(
                    text=f"Engine BUSY: active inference in progress on '{self._active_model}'",
                    finish_reason="busy",
                    model_id=request.model_id,
                )

            if provider is None:
                return InferenceResult(
                    text="No active inference provider",
                    finish_reason="error",
                    model_id=request.model_id,
                )

            return await provider.generate(request)
        finally:
            self._is_generating = False
            self._generating_model = None
            self._last_used[request.model_id] = time.time()

    async def generate_stream(
        self, request: InferenceRequest
    ) -> AsyncIterator[InferenceResult]:
        """Run inference (streaming). Handles model loading and BUSY protection."""
        if self._is_generating:
            logger.warning(
                f"[BUSY-GUARD] Streaming request rejected: engine is currently generating with '{self._generating_model or self._active_model}'"
            )
            yield InferenceResult(
                text=f"Engine BUSY: active inference in progress on '{self._generating_model or self._active_model}'",
                finish_reason="busy",
                model_id=request.model_id,
            )
            return

        self._is_generating = True
        self._generating_model = request.model_id
        try:
            try:
                provider = await self._ensure_model_loaded(request.model_id)
            except EngineBusyError as e:
                logger.warning(f"[BUSY-GUARD] Streaming request rejected: {e}")
                yield InferenceResult(
                    text=f"Engine BUSY: active inference in progress on '{self._active_model}'",
                    finish_reason="busy",
                    model_id=request.model_id,
                )
                return

            if provider is None:
                yield InferenceResult(
                    text="No active inference provider",
                    finish_reason="error",
                    model_id=request.model_id,
                )
                return

            async for chunk in provider.generate_stream(request):
                yield chunk
        finally:
            self._is_generating = False
            self._generating_model = None
            self._last_used[request.model_id] = time.time()

    async def cancel_generation(self, request_id: str, model_id: Optional[str] = None) -> None:
        """Cancel an in-progress generation."""
        if model_id and model_id in self._model_configs:
            config = self._model_configs[model_id]
            provider_id = config.get("provider_id")
            provider = self.registry.get_provider(provider_id) if provider_id else self.registry.active_provider
        else:
            provider = self.registry.active_provider
            
        if provider:
            await provider.cancel_generation(request_id)

    def touch_activity(self, model_id: Optional[str] = None) -> None:
        """Extend the residency timeout of a model based on real system events."""
        m_id = model_id or self._active_model
        if m_id:
            self._last_used[m_id] = time.time()
            logger.debug(f"[MODEL-LIFECYCLE] Activity touched for model: {m_id}")

    async def warmup_model(self, model_id: str) -> None:
        """Pre-warm a model in the background at startup without blocking."""
        logger.info(f"[MODEL-LIFECYCLE] Warmup initiated for model: {model_id}")
        try:
            await self._ensure_model_loaded(model_id)
            logger.info(f"[MODEL-LIFECYCLE] Warmup completed for model: {model_id}")
        except Exception as e:
            logger.error(f"[MODEL-LIFECYCLE] Warmup failed for model {model_id}: {e}")

    # ── Model Loading ──────────────────────────────────────────

    async def _ensure_model_loaded(self, model_id: str) -> InferenceProvider:
        """Ensure a model is loaded. Lazy load if needed.
        Implements BUSY guard, physical model identity reuse, and atomic swap."""
        if model_id not in self._model_configs:
            raise ValueError(f"Model '{model_id}' not registered")

        config = self._model_configs[model_id]
        provider_id = config.get("provider_id")
        
        provider = self.registry.get_provider(provider_id) if provider_id else self.registry.active_provider
        
        if provider is None:
            raise RuntimeError(f"No provider found for model '{model_id}' (provider_id={provider_id})")

        target_physical_id = self.get_physical_identity(model_id)

        # 0. BUSY GUARD: If another model is currently actively generating, reject transition!
        if self._is_generating and self._generating_model and self._generating_model != model_id:
            gen_physical = self.get_physical_identity(self._generating_model)
            if gen_physical != target_physical_id:
                raise EngineBusyError(
                    f"Engine is BUSY generating with active model '{self._generating_model}'. "
                    f"Transition to '{model_id}' rejected."
                )

        # 1. Fast-path: Check if the model is directly reported loaded by the provider (without lock)
        if await provider.is_model_loaded(model_id):
            self._active_model = model_id
            self._active_physical_model = target_physical_id
            return provider

        # 2. Acquire load serialization lock for swap/load operations
        async with self._load_lock:
            # Re-check fast-path under lock (double-checked locking pattern)
            if await provider.is_model_loaded(model_id):
                self._active_model = model_id
                self._active_physical_model = target_physical_id
                return provider

            # Physical Identity Reuse: Check if another logical role sharing the same provider
            # and canonical physical artifact is already resident
            all_providers = self.registry.get_all_providers()
            for p_id, p_instance in all_providers.items():
                if p_instance == provider:
                    loaded = await p_instance.loaded_models()
                    for loaded_id in loaded:
                        if self.get_physical_identity(loaded_id) == target_physical_id:
                            self._active_model = model_id
                            self._active_physical_model = target_physical_id
                            now = time.time()
                            self._last_used[model_id] = now
                            self._last_used[loaded_id] = now
                            logger.info(
                                f"[MODEL-REUSE] Logical alias '{model_id}' reusing active physical model "
                                f"'{loaded_id}' ({target_physical_id})"
                            )
                            return provider

            # 3. Model Swap: If another physical model is loaded and we're in single-model mode,
            # unload it across all providers in the registry first to free 100% VRAM
            if self.hardware.tier != HardwareTier.PERFORMANCE:
                for p_id, p_instance in all_providers.items():
                    loaded = await p_instance.loaded_models()
                    for loaded_id in loaded:
                        loaded_physical = self.get_physical_identity(loaded_id)
                        if loaded_physical != target_physical_id or p_instance != provider:
                            logger.info(f"[MODEL-SWAP] Swapping active model: {loaded_id} ({p_id}) → {model_id} ({provider_id})")
                            await p_instance.unload_model(loaded_id)
                            self._loaded_at.pop(loaded_id, None)
                            self._last_used.pop(loaded_id, None)
                            if self._active_model == loaded_id:
                                self._active_model = None
                                self._active_physical_model = None

            # 4. Observability / Telemetry check: check resources after previous model is unloaded
            await self._check_resources(config["estimated_vram_mb"])

            # 4.5 Model-Aware ResourceBudgetResolver check (when configured)
            pending_budget = None
            if self._resource_resolver is not None:
                vram_free = get_vram_free_mb() or self.hardware.gpu.vram_free_mb
                budget = self._resource_resolver.resolve(
                    model_id=model_id,
                    vram_total_mb=self.hardware.gpu.vram_total_mb,
                    vram_free_mb=vram_free,
                )
                logger.info(
                    f"[RESOURCE-BUDGET] model={budget.model_id} provider={budget.provider} "
                    f"hw={budget.hardware_class} vram_free={budget.vram_free_mb}MB "
                    f"usable={budget.usable_vram_mb}MB est={budget.estimated_model_vram_mb}MB "
                    f"ngl={budget.effective_ngl} ctx={budget.effective_context_budget} "
                    f"out_max={budget.effective_max_output_tokens} "
                    f"eligibility={budget.eligibility} status={budget.validation_status} "
                    f"reason={budget.reason!r}"
                )
                if budget.eligibility in ("UNSUITABLE", "UNVALIDATED") or budget.validation_status != "validated":
                    self._active_model = None
                    self._active_physical_model = None
                    self._last_resource_budget = None
                    self._last_resource_budget_physical = None
                    raise RuntimeError(
                        f"Model '{model_id}' rejected by ResourceBudgetResolver "
                        f"(eligibility={budget.eligibility}, status={budget.validation_status}): {budget.reason}"
                    )
                pending_budget = budget

            # 5. Load the target model with explicit failure state protection
            if pending_budget is not None and hasattr(provider, "set_resolved_context_size"):
                provider.set_resolved_context_size(model_id, int(pending_budget.effective_context_budget))
            logger.info(f"[MODEL-LOAD] Ensuring model is loaded: {model_id} (physical: {target_physical_id})")
            try:
                await provider.load_model(model_id, config["path"])
            except Exception as e:
                self._active_model = None
                self._active_physical_model = None
                self._last_resource_budget = None
                self._last_resource_budget_physical = None
                logger.error(f"[MODEL-LOAD-FAIL] Target model '{model_id}' failed to load: {e}")
                raise

            self._active_model = model_id
            self._active_physical_model = target_physical_id
            self._last_resource_budget = pending_budget
            self._last_resource_budget_physical = target_physical_id if pending_budget is not None else None
            now = time.time()
            self._last_used[model_id] = now
            self._loaded_at[model_id] = now
            logger.info(f"[MODEL-LIFECYCLE] Model loaded successfully: {model_id}")
            return provider

    @asynccontextmanager
    async def execution_lease(self, model_id: str):
        """Hold generation protection across model load, context resolution, allocation, and streaming."""
        if self._is_generating:
            raise EngineBusyError(
                f"Engine is BUSY generating with active model '{self._generating_model or self._active_model}'."
            )
        self._is_generating = True
        self._generating_model = model_id
        try:
            provider = await self._ensure_model_loaded(model_id)
            if provider is None:
                raise RuntimeError("No active inference provider")
            ctx = self.get_effective_context(model_id)
            if ctx is not None:
                ctx_source = "resource_budget"
            else:
                cfg = self._model_configs.get(model_id, {})
                raw_ctx = cfg.get("context_size")
                if isinstance(raw_ctx, int) and not isinstance(raw_ctx, bool) and raw_ctx > 0:
                    ctx = raw_ctx
                    ctx_source = "model_config"
                else:
                    ctx = 2048
                    ctx_source = "default"
            snapshot = ExecutionSnapshot(
                model_id=model_id,
                physical_id=self.get_physical_identity(model_id),
                provider_id=self._model_configs.get(model_id, {}).get("provider_id"),
                effective_context_budget=int(ctx),
                ctx_source=ctx_source,
            )
            yield provider, snapshot
        finally:
            self._is_generating = False
            self._generating_model = None
            self._last_used[model_id] = time.time()

    def get_effective_context(self, model_id: str) -> Optional[int]:
        """Return effective context budget only if it matches the currently active model or physical artifact."""
        budget = self._last_resource_budget
        if budget is None or self._active_model != model_id:
            return None
        if getattr(budget, "model_id", None) == model_id:
            return int(budget.effective_context_budget)
        if model_id in self._model_configs:
            target_physical = self.get_physical_identity(model_id)
            if self._last_resource_budget_physical is not None and self._last_resource_budget_physical == target_physical:
                return int(budget.effective_context_budget)
        return None

    async def _check_resources(self, required_vram_mb: int) -> None:
        """OBSERVABILITY / TELEMETRY ONLY.
        Logs warnings when free VRAM or RAM is below registered thresholds.
        This is NOT a blocking safety gate; it informs monitoring systems
        and operators of memory pressure without preventing execution."""
        # RAM check
        available_ram = get_ram_available_mb()
        if available_ram > 0 and available_ram < self._anti_oom_threshold_mb:
            logger.warning(
                f"Low RAM: {available_ram}MB available "
                f"(threshold: {self._anti_oom_threshold_mb}MB)"
            )

        # VRAM check
        free_vram = get_vram_free_mb()
        if free_vram > 0 and required_vram_mb > free_vram:
            logger.warning(
                f"VRAM may be insufficient: need ~{required_vram_mb}MB, "
                f"have {free_vram}MB free"
            )

    # ── Background Tasks ───────────────────────────────────────

    async def _unload_loop(self) -> None:
        """Background loop to unload idle models (dynamic unloading)."""
        while self._running:
            try:
                # Sleep dynamically based on configured unload timeout
                sleep_interval = min(5.0, max(1.0, self._model_unload_timeout))
                await asyncio.sleep(sleep_interval)

                # Protect active inference: never unload models while inference is running
                if self._is_generating:
                    continue

                all_providers = self.registry.get_all_providers()
                now = time.time()

                for p_id, provider in all_providers.items():
                    loaded = await provider.loaded_models()
                    for model_id in loaded:
                        # 1. Check Idle Timeout
                        last_used = self._last_used.get(model_id, 0)
                        idle_time = now - last_used

                        # 2. Check Absolute Lifetime
                        loaded_at = self._loaded_at.get(model_id, now)
                        lifetime = now - loaded_at

                        if idle_time > self._model_unload_timeout:
                            logger.info(
                                f"[MODEL-UNLOAD] Unloading idle model: {model_id} "
                                f"(idle for {idle_time:.1f}s, threshold {self._model_unload_timeout}s)"
                            )
                            await provider.unload_model(model_id)
                            self._last_used.pop(model_id, None)
                            self._loaded_at.pop(model_id, None)
                            if self._active_model == model_id:
                                self._active_model = None
                                self._active_physical_model = None
                        elif lifetime > self._model_absolute_lifetime:
                            logger.info(
                                f"[MODEL-UNLOAD] Force recycling model: {model_id} "
                                f"(absolute lifetime {lifetime:.1f}s exceeded limit of {self._model_absolute_lifetime}s)"
                            )
                            await provider.unload_model(model_id)
                            self._last_used.pop(model_id, None)
                            self._loaded_at.pop(model_id, None)
                            if self._active_model == model_id:
                                self._active_model = None
                                self._active_physical_model = None

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Unload loop error: {e}")

    # ── Status & Metrics ───────────────────────────────────────

    @property
    def active_model(self) -> Optional[str]:
        return self._active_model

    @property
    def active_physical_model(self) -> Optional[str]:
        return self._active_physical_model

    async def get_status(self) -> dict:
        """Get engine status for /v1/status endpoint."""
        provider = self.registry.active_provider
        provider_metrics = {}
        if provider:
            provider_metrics = await provider.get_metrics()

        now = time.time()
        residency_stats = {}
        for m_id in self._last_used:
            last_used = self._last_used.get(m_id, 0)
            loaded_at = self._loaded_at.get(m_id, last_used)
            residency_stats[m_id] = {
                "idle_duration_sec": now - last_used,
                "lifetime_duration_sec": now - loaded_at,
                "idle_timeout_sec": self._model_unload_timeout,
                "absolute_lifetime_sec": self._model_absolute_lifetime,
            }

        return {
            "active_model": self._active_model,
            "active_physical_model": self._active_physical_model,
            "hardware_tier": self.hardware.tier.value,
            "max_vram_mb": self._max_vram_mb,
            "gpu": {
                "name": self.hardware.gpu.name,
                "vram_total_mb": self.hardware.gpu.vram_total_mb,
                "vram_free_mb": get_vram_free_mb() or self.hardware.gpu.vram_free_mb,
            },
            "ram_available_mb": get_ram_available_mb() or self.hardware.memory.available_mb,
            "provider": provider_metrics,
            "registered_models": list(self._model_configs.keys()),
            "residency": residency_stats,
        }

    def get_registered_models(self) -> list[dict]:
        """Get list of registered models for /v1/models endpoint."""
        models = []
        for model_id, config in self._model_configs.items():
            models.append({
                "id": model_id,
                "object": "model",
                "owned_by": "as-code",
                "type": config["type"],
                "estimated_vram_mb": config["estimated_vram_mb"],
            })
        return models
