"""
AS Core — LiteRT Embedded Persistent Engine Provider

Uses the native Python FFI API of litert_lm to run GPU-resident inference,
reusing the existing EngineManager lifecycle and residency policies.
"""

from __future__ import annotations

import asyncio
import gc
import logging
import sys
import threading
import time
from typing import AsyncIterator, Optional

import os

# Optionally locate litert-lm installed via uv tools for the current user (or LITERT_LM_PATH env override)
_default_uv_litert = os.path.join(
    os.environ.get("APPDATA", ""), "uv", "tools", "litert-lm", "Lib", "site-packages"
)
LITERT_LM_PATH = os.environ.get("LITERT_LM_PATH", _default_uv_litert)
if LITERT_LM_PATH and os.path.isdir(LITERT_LM_PATH) and LITERT_LM_PATH not in sys.path:
    sys.path.append(LITERT_LM_PATH)

try:
    import litert_lm
except ImportError:
    litert_lm = None

from providers.base import (
    InferenceProvider,
    InferenceRequest,
    InferenceResult,
    ProviderCapabilities,
    ProviderStatus,
    ProviderType,
)

logger = logging.getLogger("as-code.providers.litert_embedded")


class LiteRTEmbeddedProvider(InferenceProvider):
    """Inference provider using the native embedded litert_lm.Engine."""

    def __init__(
        self,
        models_dir: str = "models",
        apply_sampling: bool = False,
        reasoning_config: Optional[dict[str, dict]] = None,
    ) -> None:
        super().__init__()
        self._models_dir = models_dir
        self._apply_sampling = bool(apply_sampling)
        self._reasoning_config: dict[str, dict] = reasoning_config or {}
        self._engine: Optional[litert_lm.Engine] = None
        self._loaded_model_id: Optional[str] = None
        self._loaded_context_size: int = 2048
        self._resolved_context_sizes: dict[str, int] = {}
        self._lock = threading.Lock()
        self._available = False
        self._active_conversations: dict[str, object] = {}

    def set_resolved_context_size(self, model_id: str, context_size: int) -> None:
        """Accept authoritative context budget resolved by EngineManager's ResourceBudgetResolver."""
        if isinstance(context_size, int) and not isinstance(context_size, bool) and context_size > 0:
            self._resolved_context_sizes[model_id] = context_size

    def _apply_thinking_config(self, kwargs: dict, model_id: str, request: Optional[InferenceRequest] = None) -> None:
        """Attach ThinkingConfig + KV-cache channel filtering when enabled by model config or reasoning_effort='HIGH'."""
        m_cfg = self._reasoning_config.get(model_id) or {}
        thinking_mode = str(m_cfg.get("thinking", "off")).strip().lower()
        effort = str(getattr(request, "reasoning_effort", "NORMAL") or "NORMAL").strip().upper()
        should_think = (thinking_mode == "on") or (effort == "HIGH")
        if not should_think:
            return
        if litert_lm is None or not hasattr(litert_lm, "ThinkingConfig"):
            logger.warning(f"[REASONING-CFG] model={model_id} ThinkingConfig unavailable in litert_lm")
            return
        raw_budget = m_cfg.get("thinking_token_budget")
        req_out = getattr(request, "max_tokens", None) or 1024
        if isinstance(raw_budget, int) and not isinstance(raw_budget, bool) and raw_budget > 0:
            budget = raw_budget
        else:
            budget = min(512, max(128, int(req_out) // 4))
        max_ctx = max(512, int(self._loaded_context_size or 2048))
        # Ensure thinking never consumes 100% of max_output_tokens (which yields blank visible output)
        out_cap = max(64, int(req_out) // 2) if isinstance(req_out, int) and req_out > 0 else (max_ctx // 4)
        budget = min(budget, max_ctx // 4, out_cap)
        try:
            kwargs["thinking_config"] = litert_lm.ThinkingConfig(
                enable_thinking=True,
                thinking_token_budget=budget,
            )
            kwargs["filter_channel_content_from_kv_cache"] = True
            logger.info(
                f"[REASONING-CFG] provider=litert model={model_id} "
                f"effort={effort} thinking=on budget={budget} filter_kv_cache=True"
            )
        except (ValueError, TypeError) as e:
            logger.warning(f"[REASONING-CFG] provider=litert model={model_id} applied=false reason={e!r}")

    def _build_conversation_kwargs(self, history: list[dict], request: InferenceRequest) -> dict:
        """Build create_conversation kwargs; identical to legacy when flags are off."""
        kwargs: dict = {"messages": history}
        if self._apply_sampling:
            sampler_cfg = None
            if litert_lm is not None and hasattr(litert_lm, "SamplerConfig"):
                s_args = {}
                if request.temperature is not None:
                    s_args["temperature"] = request.temperature
                if request.top_k is not None:
                    s_args["top_k"] = request.top_k
                if request.top_p is not None:
                    s_args["top_p"] = request.top_p
                if s_args:
                    try:
                        sampler_cfg = litert_lm.SamplerConfig(**s_args)
                    except (ValueError, TypeError) as e:
                        logger.warning(f"[PARAM-APPLY] provider=litert applied=false reason={e!r}")
                        sampler_cfg = None
            else:
                logger.warning("[PARAM-APPLY] provider=litert applied=false reason='SamplerConfig unavailable'")

            if sampler_cfg is not None:
                kwargs["sampler_config"] = sampler_cfg

            max_out = None
            if isinstance(request.max_tokens, int) and not isinstance(request.max_tokens, bool) and request.max_tokens > 0:
                kwargs["max_output_tokens"] = request.max_tokens
                max_out = request.max_tokens

            if sampler_cfg is not None or max_out is not None:
                logger.info(
                    f"[PARAM-APPLY] provider=litert applied={sampler_cfg is not None} "
                    f"temperature={request.temperature} top_k={request.top_k} "
                    f"top_p={request.top_p} max_output_tokens={max_out}"
                )

        self._apply_thinking_config(kwargs, request.model_id, request)
        return kwargs

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            supports_gpu=True,
            supports_npu=False,
            supports_streaming=True,
            supports_speculative_decoding=False,
            supports_multi_model=False,  # Single-model active policy
            supports_vision=False,
            supports_audio=False,
            max_context_length=self._loaded_context_size,
            supported_quantizations=("int4",),
            provider_type=ProviderType.LITERT_NATIVE,
        )

    # ── Lifecycle ──────────────────────────────────────────────

    async def initialize(self) -> None:
        """Initialize the provider and check if litert_lm is available."""
        self._status = ProviderStatus.INITIALIZING
        if litert_lm is not None:
            self._available = True
            self._status = ProviderStatus.READY
            logger.info("[LITERT-EMBEDDED] Provider initialized successfully. litert_lm is available.")
        else:
            self._available = False
            self._status = ProviderStatus.ERROR
            self._last_error = "litert_lm Python module could not be imported from the configured path."
            logger.error(f"[LITERT-EMBEDDED] {self._last_error}")

    async def shutdown(self) -> None:
        """Release the engine and free GPU memory."""
        self._status = ProviderStatus.SHUTTING_DOWN
        def _exit():
            with self._lock:
                if self._engine is not None:
                    logger.info(f"[LITERT-EMBEDDED] Shutdown: Unloading engine '{self._loaded_model_id}'")
                    try:
                        self._engine.__exit__(None, None, None)
                    except Exception as e:
                        logger.warning(f"Error calling __exit__ on engine: {e}")
                    self._engine = None
                    self._loaded_model_id = None
                    # PYTHON OBJECT CLEANUP: Collects dereferenced Python objects only; 0 impact on WebGPU/Dawn VRAM
                    gc.collect()
        await asyncio.to_thread(_exit)
        self._status = ProviderStatus.SHUTDOWN
        logger.info("[LITERT-EMBEDDED] Provider shutdown complete.")

    # ── Model Management ───────────────────────────────────────

    async def load_model(self, model_id: str, model_path: str) -> None:
        if not self._available:
            raise RuntimeError("litert_lm package is not available.")

        t0 = time.time()
        logger.info(f"[MODEL-LOAD] Loading model persist-engine: {model_id} (path: {model_path})")

        def _load():
            with self._lock:
                # Enforce single-model active policy: unload old before loading new
                if self._engine is not None:
                    logger.info(f"[MODEL-SWAP] Auto-unloading active model '{self._loaded_model_id}' before loading '{model_id}'")
                    try:
                        self._engine.__exit__(None, None, None)
                    except Exception as e:
                        logger.warning(f"Error during swap exit: {e}")
                    self._engine = None
                    self._loaded_model_id = None
                    # PYTHON OBJECT CLEANUP: Collects dereferenced Python objects only; 0 impact on WebGPU/Dawn VRAM
                    gc.collect()

                # S1.6: Prefer context budget resolved by ResourceBudgetResolver when available,
                # falling back to per-model config or global max_context_length.
                resolved_ctx = self._resolved_context_sizes.get(model_id)
                if isinstance(resolved_ctx, int) and not isinstance(resolved_ctx, bool) and resolved_ctx > 0:
                    max_ctx = resolved_ctx
                else:
                    try:
                        from config.settings import get_settings
                        settings = get_settings()
                        model_cfg = settings.models.get(model_id, {}) if hasattr(settings, "models") else {}
                        raw_ctx = model_cfg.get("context_size")
                        if isinstance(raw_ctx, int) and not isinstance(raw_ctx, bool) and raw_ctx > 0:
                            max_ctx = raw_ctx
                        else:
                            max_ctx = settings.max_context_length or 2048
                    except Exception:
                        max_ctx = 2048

                try:
                    engine = litert_lm.Engine(model_path, backend=litert_lm.Backend.GPU, max_num_tokens=max_ctx)
                    engine.__enter__()
                    on_gpu = True
                except Exception as e:
                    logger.warning(f"Failed to load model on GPU: {e}. Falling back to CPU backend.")
                    engine = litert_lm.Engine(model_path, backend=litert_lm.Backend.CPU, max_num_tokens=max_ctx)
                    engine.__enter__()
                    on_gpu = False

                self._engine = engine
                self._loaded_model_id = model_id
                self._loaded_context_size = max_ctx
                return on_gpu

        on_gpu = await asyncio.to_thread(_load)
        duration = time.time() - t0
        logger.info(f"[MODEL-LIFECYCLE] Loaded model '{model_id}' in {duration:.2f}s (GPU: {on_gpu})")

    async def unload_model(self, model_id: str) -> None:
        t0 = time.time()
        def _exit():
            with self._lock:
                if self._engine is not None and self._loaded_model_id == model_id:
                    logger.info(f"[MODEL-UNLOAD] Unloading model persistent-engine: {model_id}")
                    try:
                        self._engine.__exit__(None, None, None)
                    except Exception as e:
                        logger.warning(f"Error during exit: {e}")
                    self._engine = None
                    self._loaded_model_id = None
                    # PYTHON OBJECT CLEANUP: Collects dereferenced Python objects only; 0 impact on WebGPU/Dawn VRAM
                    gc.collect()
        await asyncio.to_thread(_exit)
        duration = time.time() - t0
        logger.info(f"[MODEL-LIFECYCLE] Unloaded model '{model_id}' in {duration:.2f}s")

    async def is_model_loaded(self, model_id: str) -> bool:
        return self._engine is not None and self._loaded_model_id == model_id

    async def loaded_models(self) -> list[str]:
        if self._engine is not None and self._loaded_model_id:
            return [self._loaded_model_id]
        return []

    # ── Inference ──────────────────────────────────────────────

    async def generate(self, request: InferenceRequest) -> InferenceResult:
        if self._engine is None:
            raise RuntimeError("No model loaded in persistent engine.")

        t0 = time.time()

        messages = self._resolve_messages(request)
        if messages:
            history = messages[:-1]
            query = messages[-1]["content"]
        else:
            history = []
            query = request.prompt

        def _run():
            with self._lock:
                if self._engine is None:
                    raise RuntimeError("Model was unloaded while waiting for lock.")
                conv_kwargs = self._build_conversation_kwargs(history, request)
                with self._engine.create_conversation(**conv_kwargs) as conv:
                    self._active_conversations[request.request_id] = conv
                    try:
                        return conv.send_message(query)
                    finally:
                        self._active_conversations.pop(request.request_id, None)

        resp = await asyncio.to_thread(_run)

        text = self._extract_text(resp)
        reasoning_text = self._extract_reasoning(resp)
        tokens_gen = resp.get("tokens_generated", 0) if isinstance(resp, dict) else 0
        prompt_tokens = resp.get("prompt_tokens", 0) if isinstance(resp, dict) else 0
        latency = (time.time() - t0) * 1000

        # Enforce max_tokens truncation on síncrono generation for parity
        finish_reason = "stop"
        if request.max_tokens and tokens_gen > request.max_tokens:
            # We can't rewind the engine generation state in non-streaming, but we can return truncated response
            finish_reason = "length"

        return InferenceResult(
            text=text,
            finish_reason=finish_reason,
            tokens_generated=tokens_gen,
            prompt_tokens=prompt_tokens,
            latency_ms=latency,
            tokens_per_sec=(tokens_gen / (latency / 1000.0)) if latency > 0 and tokens_gen > 0 else 0.0,
            model_id=request.model_id,
            provider_type=ProviderType.LITERT_NATIVE.value,
            reasoning_text=reasoning_text,
        )

    async def generate_stream(
        self, request: InferenceRequest
    ) -> AsyncIterator[InferenceResult]:
        if self._engine is None:
            yield InferenceResult(
                text="No model loaded in persistent engine.",
                finish_reason="error",
                model_id=request.model_id,
                provider_type=ProviderType.LITERT_NATIVE.value,
            )
            return

        q = asyncio.Queue()
        loop = asyncio.get_running_loop()

        messages = self._resolve_messages(request)
        if messages:
            history = messages[:-1]
            query = messages[-1]["content"]
        else:
            history = []
            query = request.prompt

        def thread_worker():
            try:
                with self._lock:
                    if self._engine is None:
                        raise RuntimeError("Model was unloaded while waiting for lock.")
                    conv_kwargs = self._build_conversation_kwargs(history, request)
                    with self._engine.create_conversation(**conv_kwargs) as conv:
                        self._active_conversations[request.request_id] = conv
                        try:
                            for chunk in conv.send_message_stream(query):
                                loop.call_soon_threadsafe(q.put_nowait, chunk)
                        finally:
                            self._active_conversations.pop(request.request_id, None)
                loop.call_soon_threadsafe(q.put_nowait, None)  # Sentinel for EOF
            except Exception as e:
                logger.error(f"[LITERT-EMBEDDED] Error in streaming thread: {e}")
                loop.call_soon_threadsafe(q.put_nowait, e)

        # Start worker thread
        thread = threading.Thread(target=thread_worker, daemon=True)
        thread.start()

        # Consume queue
        tokens_generated = 0
        limit_reached = False
        while True:
            item = await q.get()
            if item is None:
                break
            if isinstance(item, Exception):
                yield InferenceResult(
                    text=f"\n[Streaming Error: {item}]",
                    finish_reason="error",
                    model_id=request.model_id,
                    provider_type=ProviderType.LITERT_NATIVE.value,
                )
                break

            text_chunk = self._extract_text(item)
            reasoning_chunk = self._extract_reasoning(item)
            if reasoning_chunk and not text_chunk:
                yield InferenceResult(
                    text="",
                    finish_reason=None,
                    tokens_generated=tokens_generated,
                    model_id=request.model_id,
                    provider_type=ProviderType.LITERT_NATIVE.value,
                    reasoning_text=reasoning_chunk,
                )
                continue
            if text_chunk:
                tokens_generated += 1
                yield InferenceResult(
                    text=text_chunk,
                    finish_reason=None,
                    tokens_generated=tokens_generated,
                    model_id=request.model_id,
                    provider_type=ProviderType.LITERT_NATIVE.value,
                    reasoning_text=reasoning_chunk,
                )

                if request.max_tokens and not self._apply_sampling and tokens_generated >= request.max_tokens:
                    logger.info(f"[LITERT-EMBEDDED] Request chunk limit reached ({tokens_generated}/{request.max_tokens}). Cancelling generation.")
                    await self.cancel_generation(request.request_id)
                    limit_reached = True
                    break

        # Final stop chunk
        yield InferenceResult(
            text="",
            finish_reason="length" if limit_reached else "stop",
            tokens_generated=tokens_generated,
            model_id=request.model_id,
            provider_type=ProviderType.LITERT_NATIVE.value,
        )

    async def cancel_generation(self, request_id: str) -> None:
        conv = self._active_conversations.get(request_id)
        if conv:
            logger.info(f"[LITERT-EMBEDDED] Cancelling active conversation: {request_id}")
            def _cancel():
                try:
                    conv.cancel_process()
                except Exception as e:
                    logger.warning(f"Error calling cancel_process: {e}")
            await asyncio.to_thread(_cancel)

    # ── Health & Telemetry ─────────────────────────────────────

    async def health_check(self) -> bool:
        return self._available

    async def get_metrics(self) -> dict:
        return {
            "provider_type": ProviderType.LITERT_NATIVE.value,
            "status": self._status.value,
            "available": self._available,
            "loaded_models": await self.loaded_models(),
        }

    # ── Helpers ────────────────────────────────────────────────

    def _extract_reasoning(self, val) -> str:
        """Extract separate thought channel content (never mixed into final text)."""
        if not val:
            return ""
        channels = None
        if hasattr(val, "channels") and isinstance(val.channels, dict):
            channels = val.channels
        elif isinstance(val, dict) and isinstance(val.get("channels"), dict):
            channels = val.get("channels")
        if channels:
            thought = channels.get("thought")
            if isinstance(thought, str) and thought:
                return thought
        return ""

    def _extract_text(self, val) -> str:
        if not val:
            return ""
        if isinstance(val, str):
            return val
        if isinstance(val, dict):
            content = val.get("content", "")
            if isinstance(content, list):
                parts = []
                for item in content:
                    if isinstance(item, dict):
                        parts.append(item.get("text", ""))
                    elif isinstance(item, str):
                        parts.append(item)
                return "".join(parts)
            elif isinstance(content, str):
                return content
        return ""

    def _resolve_messages(self, request: InferenceRequest) -> list[dict]:
        """Prefer structured request.messages; fall back to legacy prompt parsing."""
        if request.messages:
            messages: list[dict] = []
            has_system = any(m.get("role") == "system" for m in request.messages)
            if request.system_prompt and not has_system:
                messages.append({"role": "system", "content": request.system_prompt})
            for m in request.messages:
                role = m.get("role")
                content = m.get("content")
                if role in ("system", "user", "assistant") and content is not None:
                    messages.append({"role": role, "content": content})
            if messages:
                return messages
        return self._parse_prompt_to_messages(request.prompt, request.system_prompt)

    def _parse_prompt_to_messages(self, prompt: str, system_prompt: Optional[str] = None) -> list[dict]:
        """Reconstruct chat messages array from a compiled prompt string."""
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})

        parts = prompt.split("\n\n")
        for part in parts:
            part = part.strip()
            if not part:
                continue
            if part.startswith("System: "):
                messages.append({"role": "system", "content": part[len("System: "):]})
            elif part.startswith("User: "):
                messages.append({"role": "user", "content": part[len("User: "):]})
            elif part.startswith("Assistant:"):
                content = part[len("Assistant:"):].strip()
                if content:
                    messages.append({"role": "assistant", "content": content})
            elif part.startswith("Tool Output "):
                idx = part.find("): ")
                if idx != -1:
                    content = part[idx + 3:]
                    messages.append({"role": "tool", "content": content})
                else:
                    messages.append({"role": "tool", "content": part})
        return messages
