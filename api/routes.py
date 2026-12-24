"""
AS Code — API Routes

OpenAI-compatible endpoints:
- POST /v1/chat/completions — Chat inference (streaming + non-streaming)
- GET  /v1/models           — List available models
- GET  /v1/status           — System status (AS Code extension)
- POST /v1/cancel           — Cancel generation (AS Code extension)
- GET  /v1/providers        — List providers (AS Code extension)
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from pydantic import BaseModel
from api.models import (
    ChatCompletionChoice,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatMessage,
    ModelInfo,
    ModelListResponse,
    StatusResponse,
    UsageInfo,
)
from api.streaming import stream_inference_results
from api.document_service import get_document_service
from api.database import get_db
from config.settings import get_settings
from providers.base import InferenceRequest
from router.smart_router import SmartRouter

logger = logging.getLogger("as-code.api.routes")

router = APIRouter(prefix="/v1", tags=["OpenAI Compatible"])


# ── POST /v1/chat/completions ──────────────────────────────────


@router.post("/chat/completions")
async def chat_completions(
    body: ChatCompletionRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """OpenAI-compatible chat completion endpoint.

    Supports:
    - Streaming (SSE) and non-streaming responses
    - Smart routing via model="auto"
    - Explicit model selection
    - Temperature and token control
    - RAG NotebookLM context injection into SYSTEM prompt (X-Enable-RAG / X-Mode / X-Pipeline headers)
    - Skill prompt injection (X-Skill header)
    - Working Memory injection (X-Session-Id header)
    - Runtime Coordinator (workflow state, task progression, suggestions)
    """
    engine = getattr(request.app.state, "engine", None)
    smart_router = getattr(request.app.state, "router", None) or SmartRouter()
    settings = getattr(request.app.state, "settings", None) or get_settings()

    # Generate request ID for tracking and cancellation
    request_id = body.get_request_id()

    # Get the last user message for routing
    user_message = body.get_last_user_message()
    if not user_message:
        raise HTTPException(status_code=400, detail="No user message provided")

    # Validate explicit model if requested (R10)
    model_param = body.model if body.model and body.model != "auto" else None
    if model_param:
        registered = []
        if engine and hasattr(engine, "get_registered_models"):
            registered = [m["id"] for m in engine.get_registered_models()]
        elif settings and hasattr(settings, "models") and settings.models:
            registered = list(settings.models.keys())
        else:
            registered = ["chat", "code", "reasoning", "olmoe"]

        if model_param not in registered:
            raise HTTPException(
                status_code=404,
                detail=f"Model '{model_param}' is not registered or unavailable",
            )

    resident_model = getattr(request.app.state, "selected_model", None)
    model_id, _ = smart_router.route(user_message, model_param, resident_model=resident_model)

    if not engine:
        raise HTTPException(status_code=503, detail="Inference engine not ready")

    session_id = request.headers.get("X-Session-Id", "default_session")

    # Persist user message in chat history
    try:
        from runtime.projects.manager import ProjectManager
        pm = ProjectManager()
        pm.add_chat_message(db, session_id, role="user", content=user_message)
    except Exception as e:
        logger.error(f"Failed to save user message to history: {e}")

    
    # ── Stateless Pending Skill Interception (Phase 4.1.4) ─────────
    from runtime.coordinator.state_store import get_pending_skill_store
    pending_store = get_pending_skill_store()
    pending_capability = pending_store.get_pending(session_id)
    
    if pending_capability:
        clean_msg = user_message.strip().lower()
        
        # Check language
        spanish_indicators = {"el", "la", "los", "las", "es", "que", "en", "un", "una", "del", "al", "como", "con", "por", "para", "mi", "mis", "de", "no", "cual"}
        msg_words = set(clean_msg.split())
        is_spanish = len(msg_words & spanish_indicators) >= 1 or any(c in clean_msg for c in ["¿", "á", "é", "í", "ó", "ú", "ñ", "si", "sí"])
        
        is_yes = clean_msg in ("si", "sí", "yes", "y", "claro", "aceptar", "ok", "confirmar")
        is_no = clean_msg in ("no", "cancelar", "cancel", "reject", "n", "denegar")
        
        if is_yes:
            pending_store.clear_pending(session_id)
            if is_spanish:
                response_text = f"🛠️ Funcionalidad en construcción (creación de skill para '{pending_capability}')."
            else:
                response_text = f"🛠️ Feature under construction (skill creation for '{pending_capability}')."
        elif is_no:
            pending_store.clear_pending(session_id)
            if is_spanish:
                response_text = "Operación cancelada."
            else:
                response_text = "Operation canceled."
        else:
            if is_spanish:
                response_text = f"No he entendido tu respuesta. ¿Deseas crear una nueva habilidad (skill) para '{pending_capability}'? (Sí/No)"
            else:
                response_text = f"I didn't understand your response. Would you like to create a new skill for '{pending_capability}'? (Yes/No)"
                
        if body.stream:
            from providers.base import InferenceResult
            async def stream_pending_msg():
                yield InferenceResult(text=response_text, model_id=body.model)
                yield InferenceResult(text="", finish_reason="stop", model_id=body.model)
                
            return StreamingResponse(
                stream_inference_results(stream_pending_msg(), body.model, request_id),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "X-Accel-Buffering": "no",
                    "X-Request-ID": request_id,
                },
            )
        else:
            return ChatCompletionResponse(
                id=f"chatcmpl-{uuid.uuid4().hex[:12]}",
                model=body.model,
                choices=[
                    ChatCompletionChoice(
                        index=0,
                        message=ChatMessage(role="assistant", content=response_text),
                        finish_reason="stop",
                    )
                ],
                usage=UsageInfo(
                    prompt_tokens=0,
                    completion_tokens=0,
                    total_tokens=0
                )
            )

    skill_id = request.headers.get("X-Skill")
    skill_service = getattr(request.app.state, "skill_service", None)

    # ── Single Effective Output Budget Resolution (S1.1) ──────────
    default_max_tokens = int(getattr(settings, "max_tokens", 1024) or 1024)
    model_cfg = settings.models.get(model_id, {}) if settings and hasattr(settings, "models") else {}
    model_max_output = model_cfg.get("max_output_tokens") or model_cfg.get("context_size")
    out_src_raw = getattr(body, "max_tokens_source", None)
    if out_src_raw == "explicit" and "max_tokens" in body.model_fields_set and body.max_tokens is not None:
        resolved_max_tokens = int(body.max_tokens)
    elif model_max_output:
        resolved_max_tokens = int(model_max_output)
    elif "max_tokens" in body.model_fields_set and body.max_tokens is not None:
        resolved_max_tokens = int(body.max_tokens)
    else:
        resolved_max_tokens = default_max_tokens
    if model_max_output and resolved_max_tokens > int(model_max_output):
        resolved_max_tokens = int(model_max_output)

    # ── Runtime Contract (Subfase 1A / Continuity) ──────────────
    import time
    from runtime.coordinator.models import RuntimeContract
    from runtime.coordinator.state_store import LightweightStateStore
    
    state_store = LightweightStateStore(db)
    snapshot = state_store.load_session_state(session_id)
    snapshot.turn_number += 1
    
    # Resolve previous user message from multi-turn history
    previous_user_message = None
    if len(body.messages) >= 3:
        user_msgs = [msg.content for msg in body.messages if msg.role == "user"]
        if len(user_msgs) >= 2:
            # The last element is user_message, so the second to last is user_msgs[-2]
            previous_user_message = user_msgs[-2]
            
    contract = RuntimeContract(
        request_id=request_id,
        session_id=session_id,
        model_id=model_id,
        user_message=user_message,
        previous_user_message=previous_user_message,
        manual_skill=skill_id,
        timestamp=time.time(),
        profile=body.profile,
        reasoning_effort=(body.reasoning_effort or "NORMAL"),
        snapshot=snapshot,
        language_confidence_threshold=2,
        explicit_reset=any(user_message.lower().startswith(cmd) for cmd in ['/reset', '/clear', '/new'])
    )
    logger.info(f"[HARDENING-CONTRACT] Created RuntimeContract: id={contract.request_id} session={contract.session_id} has_prev={previous_user_message is not None} turn={snapshot.turn_number}")

    # ── Pure Context Assembly (Subfase 1C/1D) ──────────────────────
    try:
        from runtime.coordinator.manager import PureCoordinator
        pure_coord = PureCoordinator()
        
        skill_service = getattr(request.app.state, "skill_service", None)
        rag_service = getattr(request.app.state, "rag_service", None)
        memory_service = getattr(request.app.state, "memory", None)
        
        graph_provider = None
        try:
            from runtime.graph.query import GraphQueryEngine
            graph_provider = GraphQueryEngine()
        except Exception as gp_err:
            logger.warning(f"Failed to instantiate GraphQueryEngine (degrading to RAG-only): {gp_err}")
            graph_provider = None

        # S1.1: Derive dynamic input_token_budget using the exact same resolved_max_tokens
        # that ContextBudgetManager.allocate() will enforce (eliminates E2B/E4B budget drift).
        _hint_ctx = (
            engine.get_effective_context(model_id)
            if engine is not None and hasattr(engine, "get_effective_context")
            else None
        )
        if _hint_ctx is None:
            _hint_ctx = int(
                model_cfg.get("context_size")
                or getattr(settings, "max_context_length", 2048)
                or 2048
            )
        _hint_safe_out = max(1, min(resolved_max_tokens, max(1, _hint_ctx // 2)))
        _hint_input_budget = max(0, _hint_ctx - _hint_safe_out)

        manifest = pure_coord.assemble(
            db=db,
            contract=contract,
            skill_service=skill_service,
            rag_service=rag_service,
            memory_service=memory_service,
            enable_rag=settings.enable_rag_mode,
            graph_provider=graph_provider,
            input_token_budget=_hint_input_budget,
        )
        system_prompt = manifest.system_prompt_snapshot
        resolved_skill = manifest.active_skill
        logger.info(f"[HARDENING-MANIFEST] PureCoordinator compiled: {manifest.model_dump_json(exclude={'system_prompt_snapshot'})}")
    except Exception as assemble_err:
        logger.error(f"PureCoordinator.assemble failed (degrading): {assemble_err}", exc_info=True)
        # Fallback to a neutral root prompt resolved via canonical helper only on coordinator failure
        from runtime.coordinator.prompts import resolve_root_prompt
        _fb_lang = getattr(snapshot, "last_language", None) or "ES"
        _fb_family = None
        if skill_id and skill_service:
            _fb_manifest = skill_service.get_skill_manifest(skill_id)
            if _fb_manifest:
                _fb_family = _fb_manifest.prompt_family
        if model_id == "code" or skill_id == "programming":
            _fb_family = "SOFTWARE_PROMPT"
        system_prompt = resolve_root_prompt(_fb_lang, _fb_family)
        resolved_skill = skill_id
        from runtime.coordinator.models import WorkflowState, ContextManifest
        manifest = ContextManifest(
            contract_id=contract.request_id,
            active_skill=resolved_skill,
            workflow_state=WorkflowState(),
            rag_enabled=False,
            system_prompt_snapshot=system_prompt
        )

    # ── Legacy session-based document injection (backward compat) ─
    legacy_session_id = request.headers.get("X-Document-Session-Id")
    if legacy_session_id and not settings.enable_rag_mode:
        doc_context = get_document_service().get_context(legacy_session_id, max_chars=8000)
        if doc_context and body.messages:
            last = body.messages[-1]
            last.content = f"{doc_context}\n\n---PREGUNTA---\n{last.content}"
            logger.info(f"[LEGACY-INJECT] session_id={legacy_session_id!r} | chars={len(doc_context)}")

    # ── Prompt Assembly Debug Log ────────────────────────────────
    logger.info(
        f"[PROMPT-ASSEMBLY] model={model_id} | "
        f"system_prompt_chars={len(system_prompt)} | "
        f"rag_enabled={manifest.rag_enabled if manifest else False} | "
        f"memory_vars={manifest.memory_variables_count if manifest else 0}"
    )

    # Semantic parameter presets (Backend Parameter Ownership)
    PRESETS = {
        "PRECISE": {"temperature": 0.1, "top_k": 10, "top_p": 0.9, "max_tokens": default_max_tokens},
        "BALANCED": {"temperature": 0.5, "top_k": 40, "top_p": 0.95, "max_tokens": default_max_tokens},
        "CREATIVE": {"temperature": 0.8, "top_k": 50, "top_p": 1.0, "max_tokens": default_max_tokens},
    }

    from runtime.coordinator.profiles import PROFILE_TO_PRESET

    # 1. Base resolution: derive default preset deterministically from Cognitive Profile
    resolved_profile = (
        getattr(manifest, "resolved_profile", None)
        or getattr(contract, "profile", None)
        or "BALANCED"
    )
    default_preset = PROFILE_TO_PRESET.get(resolved_profile, "BALANCED")

    # 2. Check for explicit Advanced / API override
    header_preset = request.headers.get("X-Runtime-Preset")
    body_preset = getattr(body, "preset", None)
    explicit_preset = header_preset or body_preset

    if explicit_preset in PRESETS and explicit_preset not in ("FROM_PROFILE", "AUTO", None):
        preset_name = explicit_preset
        logger.info(
            f"[RUNTIME-PRESET] override={preset_name} explicitly set (profile={resolved_profile})"
        )
    else:
        preset_name = default_preset
        logger.info(
            f"[RUNTIME-PRESET] resolved={preset_name} from profile={resolved_profile}"
        )

    preset = PRESETS[preset_name]
    logger.info(
        f"[SKILL-TRACE] runtime_preset_resolver: "
        f"skill={resolved_skill}, model={model_id} "
        f"-> profile={resolved_profile} "
        f"-> preset_name={preset_name}"
    )

    # Apply preset parameters; honor explicit client temperature; reuse single resolved_max_tokens (S1.1)
    if getattr(body, "temperature_source", None) == "explicit":
        temp = float(body.temperature)
    else:
        temp = preset["temperature"]
    max_tokens = resolved_max_tokens
    top_k = preset["top_k"]
    top_p = preset["top_p"]

    # Build the inference request (provider-agnostic)
    structured_messages = [
        {"role": msg.role, "content": msg.content}
        for msg in body.messages
        if msg.content is not None and msg.role in ("system", "user", "assistant")
    ]

    # Phase 4C / 3-4D.4: Bind model load, context resolution, allocation, and streaming
    # under a single EngineManager.execution_lease when streaming standard chat.
    from runtime.coordinator.context_budget import ContextBudgetManager
    from providers.base import InferenceResult

    def _build_budgeted_request(effective_ctx: int, ctx_source: str, provider_name: str):
        max_safe_output = max(1, effective_ctx // 2)
        out_source = getattr(body, "max_tokens_source", None) or (
            "explicit" if "max_tokens" in body.model_fields_set and body.max_tokens is not None and body.max_tokens_source == "explicit" else "preset"
        )
        if getattr(body, "max_tokens_source", None) == "explicit" and max_tokens > max_safe_output:
            err_msg = (
                f"Requested max_tokens ({max_tokens}) exceeds the safe output limit "
                f"({max_safe_output}) for effective context ({effective_ctx} tok)."
            )
            logger.warning(
                f"[CONTEXT-BUDGET] model={model_id} provider={provider_name} "
                f"ctx={effective_ctx} src={ctx_source} out_src=explicit "
                f"req_out={max_tokens} max_safe_out={max_safe_output} result=REJECTED"
            )
            return None, err_msg

        budget_res = ContextBudgetManager().allocate(
            effective_context_budget=effective_ctx,
            reserved_output_tokens=max_tokens,
            system_prompt=system_prompt,
            messages=structured_messages,
        )
        budget_status = "FIT" if budget_res.fits else "OVERFLOW"
        in_budget = max(0, budget_res.effective_context_budget - budget_res.reserved_output_tokens)
        _cbm = ContextBudgetManager()
        _sys_tok = _cbm.count_tokens(system_prompt) if system_prompt else 0
        _user_tok = _cbm.count_tokens(structured_messages[-1].get("content", "")) if structured_messages else 0
        _hist_tok = sum(_cbm.count_tokens(m.get("content", "")) for m in structured_messages[:-1]) if len(structured_messages) > 1 else 0
        _rag_on = bool(manifest.rag_enabled) if manifest else False
        _graph_on = bool(getattr(manifest, "graph_used", False)) if manifest else False
        _mem_cnt = int(getattr(manifest, "memory_variables_count", 0)) if manifest else 0
        logger.info(
            f"[CONTEXT-BUDGET] model={model_id} provider={provider_name} "
            f"eff_ctx={budget_res.effective_context_budget} src={ctx_source} "
            f"input_budget={in_budget} out_src={out_source} req_out={max_tokens} safe_out={budget_res.reserved_output_tokens} "
            f"sys_tok={_sys_tok} user_tok={_user_tok} history_tok={_hist_tok} "
            f"rag_active={_rag_on} graph_active={_graph_on} mem_vars={_mem_cnt} "
            f"total_input_tok={budget_res.estimated_input_tokens} "
            f"kept={len(budget_res.messages)} dropped={budget_res.dropped_turns} "
            f"method={budget_res.estimation_method} overflow={not budget_res.fits} result={budget_status} reason={budget_res.reason!r}"
        )
        if not budget_res.fits:
            return budget_res, None
        _prompt_parts = []
        for _m in budget_res.messages:
            _r = _m.get("role")
            _c = _m.get("content", "")
            if _r == "system":
                _prompt_parts.append(f"System: {_c}")
            elif _r == "user":
                _prompt_parts.append(f"User: {_c}")
            elif _r == "assistant":
                _prompt_parts.append(f"Assistant: {_c}")
        _prompt_parts.append("Assistant:")
        budgeted_prompt = "\n\n".join(_prompt_parts) if budget_res.messages else body.build_prompt()
        inf_req = InferenceRequest(
            prompt=budgeted_prompt,
            model_id=model_id,
            temperature=temp,
            max_tokens=budget_res.reserved_output_tokens,
            top_p=top_p,
            top_k=top_k,
            stop_sequences=body.stop or [],
            stream=body.stream,
            system_prompt=system_prompt,
            messages=budget_res.messages or None,
            reasoning_effort=(body.reasoning_effort or "NORMAL"),
            request_id=request_id,
        )
        return budget_res, inf_req

    capability_gate_open = manifest.capability_gate_open if manifest else False

    if body.stream and not capability_gate_open and engine is not None and hasattr(engine, "execution_lease"):
        # Apply state mutations post-inference dispatch (Subfase 1D)
        if manifest:
            try:
                from runtime.coordinator.mutator import RuntimeStateMutator
                RuntimeStateMutator.apply_state_mutations(db, contract, manifest)
            except Exception as mut_err:
                logger.warning(f"Failed to apply state mutations in streaming flow: {mut_err}")

        async def _leased_stream():
            try:
                async with engine.execution_lease(model_id) as (provider, snap):
                    budget_res, inf_req = _build_budgeted_request(
                        effective_ctx=snap.effective_context_budget,
                        ctx_source=snap.ctx_source,
                        provider_name=snap.provider_id or model_cfg.get("provider", "unknown"),
                    )
                    if budget_res is None:
                        yield InferenceResult(text=str(inf_req), finish_reason="error", model_id=snap.model_id)
                        return
                    if not budget_res.fits or inf_req is None:
                        err_text = (
                            f"The request exceeds the model's context limit ({budget_res.reason}). "
                            "Please shorten the message or start a new chat."
                        )
                        yield InferenceResult(text=err_text, finish_reason="error", model_id=snap.model_id)
                        return
                    async for chunk in provider.generate_stream(inf_req):
                        yield chunk
            except Exception as lease_err:
                yield InferenceResult(text=str(lease_err), finish_reason="error", model_id=model_id)

        _reas_vis = str(getattr(settings, "_config", {}).get("reasoning_visibility", "off") or "off")
        return StreamingResponse(
            stream_inference_results(
                _leased_stream(), model_id, request_id, session_id, db, reasoning_visibility=_reas_vis
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
                "X-Request-ID": request_id,
            },
        )

    # S1.2: Allocate once — only pre-allocate when engine lacks execution_lease
    _has_execution_lease = engine is not None and hasattr(engine, "execution_lease")
    _reas_vis = str(getattr(settings, "_config", {}).get("reasoning_visibility", "off") or "off")
    inference_request = None
    if not _has_execution_lease:
        resolved_ctx = (
            engine.get_effective_context(model_id)
            if engine is not None and hasattr(engine, "get_effective_context")
            else None
        )
        if resolved_ctx is not None:
            effective_ctx = int(resolved_ctx)
            ctx_source = "resource_budget"
        elif model_cfg.get("context_size"):
            effective_ctx = int(model_cfg["context_size"])
            ctx_source = "model_config"
        else:
            effective_ctx = int(getattr(settings, "max_context_length", 2048) or 2048)
            ctx_source = "settings_default"

        budget_res, inference_request = _build_budgeted_request(
            effective_ctx=effective_ctx,
            ctx_source=ctx_source,
            provider_name=model_cfg.get("provider", "unknown"),
        )
        if budget_res is None:
            if body.stream:
                async def _invalid_out_stream():
                    yield InferenceResult(text=str(inference_request), finish_reason="error", model_id=model_id)
                return StreamingResponse(
                    stream_inference_results(_invalid_out_stream(), model_id, request_id, reasoning_visibility=_reas_vis),
                    media_type="text/event-stream",
                    headers={
                        "Cache-Control": "no-cache",
                        "Connection": "keep-alive",
                        "X-Accel-Buffering": "no",
                        "X-Request-ID": request_id,
                    },
                )
            raise HTTPException(status_code=400, detail=str(inference_request))
        if not budget_res.fits or inference_request is None:
            err_text = (
                f"The request exceeds the model's context limit ({budget_res.reason}). "
                "Please shorten the message or start a new chat."
            )
            if body.stream:
                async def _overflow_stream():
                    yield InferenceResult(text=err_text, finish_reason="error", model_id=model_id)
                return StreamingResponse(
                    stream_inference_results(_overflow_stream(), model_id, request_id, reasoning_visibility=_reas_vis),
                    media_type="text/event-stream",
                    headers={
                        "Cache-Control": "no-cache",
                        "Connection": "keep-alive",
                        "X-Accel-Buffering": "no",
                        "X-Request-ID": request_id,
                    },
                )
            raise HTTPException(status_code=400, detail=err_text)

    from runtime.coordinator.agent import AgentControlRunner
    agent_runner = AgentControlRunner(engine)

    if body.stream:
        # Streaming response (SSE) via AgentControlRunner under single execution_lease
        if manifest:
            try:
                from runtime.coordinator.mutator import RuntimeStateMutator
                RuntimeStateMutator.apply_state_mutations(db, contract, manifest)
            except Exception as mut_err:
                logger.warning(f"Failed to apply state mutations in streaming flow: {mut_err}")

        if _has_execution_lease:
            async def _leased_agent_stream():
                try:
                    async with engine.execution_lease(model_id) as (provider, snap):
                        b_res, inf_req = _build_budgeted_request(
                            effective_ctx=snap.effective_context_budget,
                            ctx_source=snap.ctx_source,
                            provider_name=snap.provider_id or model_cfg.get("provider", "unknown"),
                        )
                        if b_res is None:
                            yield InferenceResult(text=str(inf_req), finish_reason="error", model_id=snap.model_id)
                            return
                        if not b_res.fits or inf_req is None:
                            err_text = (
                                f"The request exceeds the model's context limit ({b_res.reason}). "
                                "Please shorten the message or start a new chat."
                            )
                            yield InferenceResult(text=err_text, finish_reason="error", model_id=snap.model_id)
                            return
                        async for chunk in agent_runner.run_inference_loop_stream(
                            db=db,
                            body=body,
                            inference_request=inf_req,
                            app_state=request.app,
                            session_id=session_id,
                            capability_gate_open=capability_gate_open,
                            leased_provider=provider,
                        ):
                            yield chunk
                except Exception as lease_err:
                    yield InferenceResult(text=str(lease_err), finish_reason="error", model_id=model_id)

            return StreamingResponse(
                stream_inference_results(
                    _leased_agent_stream(), model_id, request_id, session_id, db, reasoning_visibility=_reas_vis
                ),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "X-Accel-Buffering": "no",
                    "X-Request-ID": request_id,
                },
            )

        result_stream = agent_runner.run_inference_loop_stream(
            db=db,
            body=body,
            inference_request=inference_request,
            app_state=request.app,
            session_id=session_id,
            capability_gate_open=capability_gate_open,
        )

        return StreamingResponse(
            stream_inference_results(result_stream, model_id, request_id, session_id, db),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
                "X-Request-ID": request_id,
            },
        )
    else:
        # Non-streaming response via AgentControlRunner under single execution_lease
        start = time.perf_counter()
        if engine is not None and hasattr(engine, "execution_lease"):
            async with engine.execution_lease(model_id) as (provider, snap):
                b_res, inf_req = _build_budgeted_request(
                    effective_ctx=snap.effective_context_budget,
                    ctx_source=snap.ctx_source,
                    provider_name=snap.provider_id or model_cfg.get("provider", "unknown"),
                )
                if b_res is None:
                    raise HTTPException(status_code=400, detail=str(inf_req))
                if not b_res.fits or inf_req is None:
                    err_text = (
                        f"The request exceeds the model's context limit ({b_res.reason}). "
                        "Please shorten the message or start a new chat."
                    )
                    raise HTTPException(status_code=400, detail=err_text)
                agent_response = await agent_runner.run_inference_loop(
                    db=db,
                    body=body,
                    inference_request=inf_req,
                    app_state=request.app,
                    session_id=session_id,
                    capability_gate_open=capability_gate_open,
                    leased_provider=provider,
                )
        else:
            agent_response = await agent_runner.run_inference_loop(
                db=db,
                body=body,
                inference_request=inference_request,
                app_state=request.app,
                session_id=session_id,
                capability_gate_open=capability_gate_open,
            )
        elapsed_ms = (time.perf_counter() - start) * 1000

        # Apply state mutations post-inference dispatch (Subfase 1D)
        if manifest:
            try:
                from runtime.coordinator.mutator import RuntimeStateMutator
                RuntimeStateMutator.apply_state_mutations(db, contract, manifest)
            except Exception as mut_err:
                logger.warning(f"Failed to apply state mutations in non-streaming flow: {mut_err}")

        # Persist assistant response in chat history
        if agent_response and agent_response.choices:
            assistant_content = agent_response.choices[0].message.content
            try:
                from runtime.projects.manager import ProjectManager
                pm = ProjectManager()
                pm.add_chat_message(db, session_id, role="assistant", content=assistant_content)
                
                # Autotitle checking
                chat = pm.get_chat_by_session(db, session_id)
                if chat and (chat.title == "Nuevo Chat" or chat.title.startswith("Chat ")):
                    msgs = pm.list_chat_messages(db, session_id)
                    user_msgs = [m for m in msgs if m.role == "user"]
                    if user_msgs:
                        first_user_msg = user_msgs[0].content
                        from api.streaming import generate_auto_title
                        new_title = generate_auto_title(first_user_msg)
                        if new_title and new_title != "Nuevo Chat":
                            pm.rename_chat(db, session_id, new_title)
                            logger.info(f"[AUTOTITLE] Auto-titled chat {session_id} to '{new_title}'")
            except Exception as save_err:
                logger.error(f"Failed to save assistant response or autotitle: {save_err}")

        agent_response.latency_ms = elapsed_ms
        return agent_response


# ── GET /v1/models ─────────────────────────────────────────────


@router.get("/models", response_model=ModelListResponse)
async def list_models(request: Request):
    """List available models."""
    engine = getattr(request.app.state, "engine", None)
    settings = getattr(request.app.state, "settings", None) or get_settings()
    models_cfg = getattr(settings, "models", {}) or {}
    if engine:
        models = engine.get_registered_models()
    else:
        models = [{"id": k, "owned_by": "as-code"} for k in models_cfg.keys()]

    def _model_info(m: dict) -> ModelInfo:
        mid = m["id"]
        cfg = models_cfg.get(mid, {}) if isinstance(models_cfg, dict) else {}
        caps = list(cfg.get("capabilities") or [])
        reas_cfg = cfg.get("reasoning") if isinstance(cfg.get("reasoning"), dict) else {}
        supports_thinking = bool(
            reas_cfg.get("supports_thinking")
            or cfg.get("provider") == "litert_embedded"
        )
        measured = cfg.get("measured") if isinstance(cfg.get("measured"), dict) else None
        return ModelInfo(
            id=mid,
            owned_by=m.get("owned_by", "as-code"),
            provider=cfg.get("provider"),
            context_size=cfg.get("context_size"),
            supports_thinking=supports_thinking,
            declared_capabilities=caps,
            measured_metrics=measured,
        )

    return ModelListResponse(data=[_model_info(m) for m in models])


# ── GET /v1/status ─────────────────────────────────────────────


@router.get("/status", response_model=StatusResponse)
async def get_status(request: Request):
    """Get system status including hardware, models, and provider info."""
    engine = getattr(request.app.state, "engine", None)
    if engine:
        status = await engine.get_status()
    else:
        status = {
            "active_model": None,
            "loaded_models": [],
            "max_vram_mb": 0,
            "estimated_vram_mb": 0,
            "status": "ready",
            "active_provider": "none",
        }
    status["selected_model"] = getattr(request.app.state, "selected_model", None)
    status["active_physical_model"] = status.get("active_physical_model") or getattr(engine, "active_physical_model", None) or status.get("active_model")
    phys = status["active_physical_model"] or ""
    phys_provider = phys.split("::", 1)[0] if "::" in phys else None
    status["active_provider"] = phys_provider or getattr(getattr(engine, "registry", None), "active_provider_id", None) or (getattr(request.app.state, "settings", None).active_provider if getattr(request.app.state, "settings", None) else None)
    return StatusResponse(**status)



# ── POST /v1/models/select ─────────────────────────────────────


class ModelSelectRequest(BaseModel):
    model: str | None = None
    model_id: str | None = None


@router.post("/models/select")
async def select_model(payload: ModelSelectRequest, request: Request):
    """Explicitly select a physical resident model in the control plane."""
    target_model = payload.model or payload.model_id
    if not target_model:
        raise HTTPException(status_code=400, detail="model or model_id is required")

    engine = getattr(request.app.state, "engine", None)
    settings = getattr(request.app.state, "settings", None) or get_settings()

    registered = []
    if engine and hasattr(engine, "get_registered_models"):
        registered = [m["id"] for m in engine.get_registered_models()]
    elif settings and hasattr(settings, "models") and settings.models:
        registered = list(settings.models.keys())
    else:
        registered = ["chat", "code", "reasoning", "olmoe"]

    if target_model not in registered:
        raise HTTPException(
            status_code=404,
            detail=f"Model '{target_model}' is not registered or unavailable",
        )

    if engine and hasattr(engine, "_ensure_model_loaded"):
        try:
            await engine._ensure_model_loaded(target_model)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to load model '{target_model}': {e}")

    request.app.state.selected_model = target_model
    return {"status": "ok", "selected_model": target_model}


# ── POST /v1/cancel ────────────────────────────────────────────


@router.post("/cancel")
async def cancel_generation(request: Request, request_id: str = "", model_id: str = ""):
    """Cancel an in-progress generation."""
    if not request_id:
        raise HTTPException(status_code=400, detail="request_id required")

    engine = request.app.state.engine
    # We don't have model_id here usually, but engine.cancel_generation
    # will fall back to active_provider if not provided.
    # Pass model_id to engine so it can route to the correct provider
    await engine.cancel_generation(request_id, model_id)
    return {"status": "cancelled", "request_id": request_id, "model_id": model_id}


# ── GET /v1/providers ──────────────────────────────────────────


@router.get("/providers")
async def list_providers(request: Request):
    """List registered inference providers and their status."""
    engine = request.app.state.engine
    return engine.registry.list_providers()
