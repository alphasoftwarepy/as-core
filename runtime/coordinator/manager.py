import logging
from typing import Optional, List
from sqlalchemy.orm import Session
from api.memory_models import MemoryVariable, MemoryTask, MemoryObservation
from runtime.coordinator.models import WorkflowState, CoordinatorDecision, RuntimeContract, ContextManifest
from runtime.graph.contracts import GraphProvider
from runtime.coordinator.intent import analyze_intent
from runtime.coordinator.workflow import load_workflow_state, update_workflow, process_task_progression, predict_next_workflow_state
from runtime.coordinator.suggestions import get_suggested_skills
from runtime.coordinator.continuity_resolver import DeterministicContinuityResolver
from runtime.coordinator.prompts import resolve_root_prompt, resolve_reasoning_prompt
from runtime.coordinator.workflow_continuation import WorkflowContinuationResolver
from runtime.coordinator.profiles import (
    resolve_cognitive_profile as _resolve_profile_fn,
    PROFILE_BALANCED,
    PROFILE_CODE,
    PROFILE_REASONING,
)


logger = logging.getLogger("as-code.runtime.coordinator")

class RuntimeCoordinator:
    def __init__(self):
        pass

    def coordinate(
        self,
        db: Session,
        session_id: str,
        user_message: str,
        manual_skill: Optional[str] = None
    ) -> CoordinatorDecision:
        """
        Main coordination loop:
        1. Enforce hard memory limits to prevent bloat.
        2. Auto-progress tasks based on message content.
        3. Analyze user message intent.
        4. Resolve active skill using priority order: manual -> persistent workflow -> inferred.
        5. Update workflow state (transitions phases/focus).
        6. Get suggestions and persist them in variables.
        7. Format system prompt runtime context.
        """
        # 1. Enforce limits first
        self.enforce_memory_limits(db, session_id)

        # 2. Process task progression
        process_task_progression(db, session_id, user_message)

        # 3. Analyze intent for skills
        inferred_skills = analyze_intent(user_message, db, session_id)
        first_inferred = inferred_skills[0] if inferred_skills else None

        # 4. Resolve active skill
        # Priority order:
        #   (a) Manually activated skill (e.g. from header X-Skill)
        #   (b) Persistent workflow skill in Working Memory (wf_skill)
        # Note (Fase 2.1S): first_inferred is advisory-only (used for suggestions).
        current_state = load_workflow_state(db, session_id)
        
        resolved_skill = manual_skill
        if not resolved_skill and current_state.active_skill:
            wf_resolver = WorkflowContinuationResolver()
            if wf_resolver.resolve(
                user_message=user_message,
                current_state=current_state,
                inferred_skill=first_inferred,
                manual_skill=manual_skill,
                session_id=session_id,
            ):
                resolved_skill = current_state.active_skill

        # 5. Update workflow state transitions
        workflow_state = update_workflow(db, session_id, user_message, resolved_skill)

        # 6. Get suggestions for alternative skills and persist them in memory
        suggested = get_suggested_skills(db, session_id, user_message, workflow_state)
        
        from runtime.memory.manager import WorkingMemoryManager
        mem_mgr = WorkingMemoryManager()
        mem_mgr.set_variable(db, session_id, "wf_suggestions", ",".join(suggested))

        # 7. Generate runtime context block
        runtime_context = self.build_runtime_context_block(workflow_state, resolved_skill)

        return CoordinatorDecision(
            resolved_skill=resolved_skill,
            suggested_skills=suggested,
            workflow_state=workflow_state,
            runtime_context=runtime_context
        )

    def enforce_memory_limits(self, db: Session, session_id: str) -> None:
        """Enforce strict memory limits to avoid DB bloat & token pollution."""
        try:
            # 1. Variables: max 15 (excluding workflow variables wf_*)
            variables = db.query(MemoryVariable).filter_by(session_id=session_id).order_by(MemoryVariable.created_at.asc()).all()
            user_vars = [v for v in variables if not v.key.startswith("wf_")]
            if len(user_vars) > 15:
                excess_count = len(user_vars) - 15
                for i in range(excess_count):
                    logger.info(f"[LIMIT-ENFORCE] Trimming old variable: {user_vars[i].key}")
                    db.delete(user_vars[i])

            # 2. Tasks: max 10
            tasks = db.query(MemoryTask).filter_by(session_id=session_id).order_by(MemoryTask.created_at.asc()).all()
            if len(tasks) > 10:
                excess_count = len(tasks) - 10
                # Try to delete completed/failed tasks first
                completed_tasks = [t for t in tasks if t.status in ["completed", "failed"]]
                pending_tasks = [t for t in tasks if t.status not in ["completed", "failed"]]
                
                deleted_count = 0
                for ct in completed_tasks:
                    if deleted_count < excess_count:
                        db.delete(ct)
                        deleted_count += 1
                
                if deleted_count < excess_count:
                    # Delete oldest pending tasks if still over limit
                    for pt in pending_tasks:
                        if deleted_count < excess_count:
                            db.delete(pt)
                            deleted_count += 1

            # 3. Observations: max 20
            observations = db.query(MemoryObservation).filter_by(session_id=session_id).order_by(MemoryObservation.created_at.asc()).all()
            if len(observations) > 20:
                excess_count = len(observations) - 20
                for i in range(excess_count):
                    db.delete(observations[i])

            db.commit()
        except Exception as e:
            logger.warning(f"Error enforcing memory limits: {e}")

    def build_runtime_context_block(self, state: WorkflowState, active_skill: Optional[str]) -> str:
        """Build the runtime context block to inject into the system prompt."""
        lines = ["## RUNTIME CONTEXT"]

        # Only inject objective if it was explicitly declared by the user (not a generic heuristic)
        if state.objective:
            is_generic = (
                state.objective == f"Resolve {active_skill} task"
                or state.objective == f"Resolve {state.active_skill} task"
                or "workflow" in state.objective.lower()
                or state.objective == active_skill
                or state.objective == state.active_skill
            )
            if not is_generic:
                lines.append(f"Active objective: {state.objective}")

        # current_phase / current_focus are excluded by default to avoid prompt pollution

        if active_skill:
            lines.append(f"Active skill: {active_skill}")

        if len(lines) <= 1:
            return ""

        return "\n".join(lines).strip()

_TRIVIAL_TURNS = frozenset({
    "hola", "buenas", "buen dia", "buen día", "buenos dias", "buenos días",
    "buenas tardes", "buenas noches", "hello", "hi", "hey",
    "gracias", "muchas gracias", "thanks", "thank you",
    "ok", "okay", "dale", "perfecto", "genial", "entendido", "listo",
    "chao", "chau", "adios", "adiós", "bye",
})


def _is_trivial_turn(text: str) -> bool:
    """Return True for short greetings/acknowledgments that need zero RAG, Graph, or Memory."""
    if not text:
        return True
    cleaned = text.strip().lower().strip("!?.,;:¡¿")
    return cleaned in _TRIVIAL_TURNS


def _trim_preserving_units(text: str, max_chars: int) -> str:
    """Trim optional context without cutting lines, tables, or JSON blocks mid-structure."""
    if not text or max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    # Prefer dropping trailing paragraph blocks first
    paragraphs = text.split("\n\n")
    kept_paras: List[str] = []
    used = 0
    for p in paragraphs:
        sep = 2 if kept_paras else 0
        if used + sep + len(p) <= max_chars:
            kept_paras.append(p)
            used += sep + len(p)
        else:
            break
    if kept_paras:
        return "\n\n".join(kept_paras).strip()
    # Fall back to whole-line boundary within the first block
    lines = text.splitlines()
    kept_lines: List[str] = []
    used = 0
    for ln in lines:
        sep = 1 if kept_lines else 0
        if used + sep + len(ln) <= max_chars:
            kept_lines.append(ln)
            used += sep + len(ln)
        else:
            break
    return "\n".join(kept_lines).strip()


class PureCoordinator:
    def __init__(self):
        pass

    def assemble(
        self,
        db: Session,
        contract: RuntimeContract,
        skill_service = None,
        rag_service = None,
        memory_service = None,
        enable_rag: bool = True,
        graph_provider: Optional[GraphProvider] = None,
        input_token_budget: Optional[int] = None,
    ) -> ContextManifest:
        """
        Stateless & side-effect free assembly of the system prompt.
        """
        # 1. Analyze user intent (read-only)
        inferred_skills = analyze_intent(contract.user_message, db, contract.session_id)
        first_inferred = inferred_skills[0] if inferred_skills else None

        # 2. Resolve skill and workflow state
        # Priority order:
        #   (a) Explicit manual skill (e.g. from contract.manual_skill)
        #   (b) Valid active workflow continuation
        # Note (Fase 2.1S): first_inferred is advisory-only (used for suggestions),
        #       it has NO authority to hijack resolved_skill in normal chat.
        current_state = load_workflow_state(db, contract.session_id)
        resolved_skill = contract.manual_skill
        if not resolved_skill and current_state.active_skill:
            wf_resolver = WorkflowContinuationResolver()
            if wf_resolver.resolve(
                user_message=contract.user_message,
                current_state=current_state,
                inferred_skill=first_inferred,
                manual_skill=contract.manual_skill,
                session_id=contract.session_id,
            ):
                resolved_skill = current_state.active_skill

        logger.info(
            f"[SKILL-TRACE] skill resolver: "
            f"manual={contract.manual_skill}, "
            f"workflow_active={current_state.active_skill}, "
            f"inferred={first_inferred} "
            f"-> resolved={resolved_skill}"
        )

        # 3. Predict next workflow state (pure function)
        predicted_wf = predict_next_workflow_state(contract.user_message, resolved_skill, current_state)

        # 4. Get suggestions
        suggested = get_suggested_skills(db, contract.session_id, contract.user_message, predicted_wf)

        # 5. Continuity & Language Resolution
        resolver = DeterministicContinuityResolver()
        decision = resolver.resolve(contract)
        lang = decision.detected_language
        rag_query = decision.final_rag_query

        # 6. Root Prompt (via Prompt Family + Cognitive Profile resolution)
        prompt_family = None
        skill_manifest = None
        if resolved_skill and skill_service:
            skill_manifest = skill_service.get_skill_manifest(resolved_skill)
            if skill_manifest:
                prompt_family = skill_manifest.prompt_family

        # Cognitive profile takes authority over prompt family selection.
        # Previously this was: `if contract.model_id == "code" or resolved_skill == "programming"`
        # Now: any CODE profile (explicit or skill-derived) applies SOFTWARE_PROMPT.
        # This decouples prompt behavior from physical model identity.
        resolved_profile = PureCoordinator.resolve_cognitive_profile(
            explicit_override=getattr(contract, "profile", None),
            skill_prompt_family=prompt_family,
            user_message=contract.user_message,
        )
        if getattr(contract, "profile", None) is None:
            contract.profile = resolved_profile
        if resolved_profile == PROFILE_CODE:
            prompt_family = "SOFTWARE_PROMPT"

        root_prompt = resolve_root_prompt(lang, prompt_family)

        system_prompt = root_prompt
        _effort = str(getattr(contract, "reasoning_effort", "NORMAL") or "NORMAL").strip().upper()
        if resolved_profile == PROFILE_REASONING or _effort == "HIGH":
            reasoning_block = resolve_reasoning_prompt(lang)
            system_prompt = f"{system_prompt}\n\n{reasoning_block}"

        # 7. Inject Skill Prompt
        if resolved_skill and skill_service:
            skill_prompt = skill_service.get_skill_prompt(resolved_skill)
            if skill_prompt:
                system_prompt = f"{system_prompt}\n\n{skill_prompt}"

        # ── Capability Gate Evaluation (Phase 1.4B) ─────────────────────
        # Gate authority belongs EXCLUSIVELY to the Skill Manifest, not the physical model.
        # Previously, gate was gated on model_type (general → off, coding → on_if_skill).
        # This created a hidden physical routing path: UI had to send model_id='code' to open
        # the capability gate. That implicit coupling is eliminated here.
        #
        # New invariant:
        #   capability_gate_open = True   ←→   active Skill has uses_capabilities=True
        #   capability_gate_open = False  ←→   no Skill, or Skill has uses_capabilities=False

        skill_uses_caps = (
            skill_manifest is not None
            and getattr(skill_manifest, "uses_capabilities", False)
        )

        capability_gate_open = skill_uses_caps

        logger.info(
            f"[CAPABILITY-GATE] model_id={contract.model_id} "
            f"skill_uses_caps={skill_uses_caps} gate_open={capability_gate_open}"
        )

        if capability_gate_open:
            # 7.5 Inject Capability Instructions (Cognitive Prompt for Phase 3.5)
            if lang == "ES":
                capability_instructions = (
                    "\n\n### PROTOCOLO DE INVOCACIÓN DE CAPACIDADES\n"
                    "Si necesitas usar una capacidad del sistema local, genera un bloque JSON envuelto en triple acento grave y el identificador 'json_call'. Detén la generación de inmediato tras cerrar el bloque.\n"
                    "Formato:\n"
                    "```json_call\n"
                    "{\n"
                    "  \"capability\": \"<capability_id>\",\n"
                    "  \"action\": \"<action_name>\",\n"
                    "  \"params\": {}\n"
                    "}\n"
                    "```\n"
                )
            else:
                capability_instructions = (
                    "\n\n### CAPABILITY INVOCATION PROTOCOL\n"
                    "If you need to use a local system capability, emit a JSON block wrapped in triple backticks and the 'json_call' identifier. Stop generation immediately after closing the block.\n"
                    "Format:\n"
                    "```json_call\n"
                    "{\n"
                    "  \"capability\": \"<capability_id>\",\n"
                    "  \"action\": \"<action_name>\",\n"
                    "  \"params\": {}\n"
                    "}\n"
                    "```\n"
                )
            system_prompt = f"{system_prompt}{capability_instructions}"

            # 7.6 Inject Capability Catalog (Phase 4.1.2)
            from runtime.capabilities.registry import get_capability_registry
            from config.settings import get_settings as _get_settings
            _settings = _get_settings()
            
            registry = get_capability_registry()
            
            cap_count = len(registry.capabilities)
            approval_actions_count = sum(len(cap.approval_required_actions) for cap in registry.capabilities.values())
            
            logger.info(f"[CAPABILITY-CATALOG] capabilities={cap_count} approval_actions={approval_actions_count} lang={lang}")
            
            documents = 0
            try:
                from api.rag_models import RAGDocument
                from api.project_models import ProjectChat, ProjectDocument
                chat_proj = db.query(ProjectChat).filter(ProjectChat.session_id == contract.session_id).first()
                if chat_proj:
                    proj_doc_ids_query = db.query(ProjectDocument.document_id).filter(
                        ProjectDocument.project_id == chat_proj.project_id
                    )
                    documents = db.query(RAGDocument).filter(
                        (RAGDocument.session_id == contract.session_id) | RAGDocument.id.in_(proj_doc_ids_query)
                    ).count()
                else:
                    documents = db.query(RAGDocument).filter(RAGDocument.session_id == contract.session_id).count()
            except Exception:
                pass

            catalog_lines = []
            if lang == "ES":
                catalog_lines.append("\n### CATÁLOGO DE CAPACIDADES DISPONIBLES")
                catalog_lines.append("Solo puedes invocar las siguientes capacidades y acciones:")
                for cap_id, cap in registry.capabilities.items():
                    status = cap.check(_settings)
                    if not status.enabled:
                        continue
                    if not status.available:
                        continue
                    if cap_id == "rag" and documents == 0:
                        continue
                    status_str = "activo" if status.enabled else "inactivo"
                    actions_list = []
                    for act_name in (cap.actions or {}):
                        requires_app = " (Requiere aprobación)" if cap.requires_approval(act_name) else ""
                        actions_list.append(f"`{act_name}`{requires_app}")
                    actions_str = ", ".join(actions_list) if actions_list else "ninguna"
                    catalog_lines.append(f"- **{cap_id}** [Estado: {status_str}] - Acciones: {actions_str}")
            else:
                catalog_lines.append("\n### AVAILABLE CAPABILITIES CATALOG")
                catalog_lines.append("You are only allowed to invoke the following capabilities and actions:")
                for cap_id, cap in registry.capabilities.items():
                    status = cap.check(_settings)
                    if not status.enabled:
                        continue
                    if not status.available:
                        continue
                    if cap_id == "rag" and documents == 0:
                        continue
                    status_str = "active" if status.enabled else "inactive"
                    actions_list = []
                    for act_name in (cap.actions or {}):
                        requires_app = " (Requires Approval)" if cap.requires_approval(act_name) else ""
                        actions_list.append(f"`{act_name}`{requires_app}")
                    actions_str = ", ".join(actions_list) if actions_list else "none"
                    catalog_lines.append(f"- **{cap_id}** [Status: {status_str}] - Actions: {actions_str}")
                    
            capability_catalog = "\n".join(catalog_lines) + "\n"
            system_prompt = f"{system_prompt}{capability_catalog}"


        # 8. Inject Coordinator context
        runtime_context = self.build_runtime_context_block(predicted_wf, resolved_skill)
        if runtime_context:
            if lang == "ES":
                runtime_context = runtime_context.replace("Active objective:", "Objetivo activo:")
                runtime_context = runtime_context.replace("Current phase:", "Fase actual:")
                runtime_context = runtime_context.replace("Current focus:", "Enfoque actual:")
                runtime_context = runtime_context.replace("Active skill:", "Habilidad activa:")
                runtime_context = runtime_context.replace("pipeline", "embudo de ventas")
                runtime_context = runtime_context.replace("Resolve sales task", "Resolver tarea de ventas")
                runtime_context = runtime_context.replace("conversion", "conversión")
            system_prompt = f"{system_prompt}\n\n{runtime_context}"

        # 9. Inject Working Memory
        memory_block = ""
        memory_vars_cnt = 0
        memory_tasks_cnt = 0
        # Dynamic optional-context budget calculation (Stage 1)
        # When input_token_budget is supplied, reserve core instructions + current user msg + history headroom
        # and give ONLY the remaining pool to optional Memory/RAG/Graph blocks (no hardcoded 16000 chars).
        dynamic_budget_active = (
            isinstance(input_token_budget, int)
            and not isinstance(input_token_budget, bool)
            and input_token_budget > 0
        )
        if dynamic_budget_active:
            core_tok = ((len(system_prompt) + 2) // 3) + 16
            user_tok = max(1, (len(contract.user_message or "") + 2) // 3) + 8
            history_reserve_tok = min(256, max(32, input_token_budget // 4))
            optional_pool_tok = max(0, input_token_budget - core_tok - user_tok - history_reserve_tok)
            optional_char_pool = optional_pool_tok * 3
            char_budget = len(system_prompt) + optional_char_pool
        else:
            char_budget = 16000

        def _remaining_opt_chars() -> int:
            return max(0, char_budget - len(system_prompt) - 2)

        trivial_turn = _is_trivial_turn(contract.user_message or "")

        memory_vars_cnt = 0
        memory_tasks_cnt = 0
        memory_obs_cnt = 0
        if memory_service and not trivial_turn and (not dynamic_budget_active or _remaining_opt_chars() > 0):
            memory_block = memory_service.format_prompt_block(db, contract.session_id)
            if memory_block:
                if dynamic_budget_active:
                    rem = _remaining_opt_chars()
                    if rem > 0:
                        memory_block = _trim_preserving_units(memory_block, rem)
                        if memory_block:
                            system_prompt = f"{system_prompt}\n\n{memory_block}"
                else:
                    system_prompt = f"{system_prompt}\n\n{memory_block}"
            
            from api.memory_models import MemoryVariable, MemoryTask, MemoryObservation
            try:
                memory_vars_cnt = db.query(MemoryVariable).filter(
                    MemoryVariable.session_id == contract.session_id,
                    ~MemoryVariable.key.startswith("wf_"),
                ).count()
                memory_tasks_cnt = db.query(MemoryTask).filter_by(session_id=contract.session_id).count()
                memory_obs_cnt = db.query(MemoryObservation).filter_by(session_id=contract.session_id).count()
            except Exception:
                pass

        # 10. Inject RAG Context
        if rag_service and enable_rag and not trivial_turn and (not dynamic_budget_active or _remaining_opt_chars() > 0):
            # S2.5: Derive RAG depth/pipeline from cognitive profile and reasoning_effort, not physical model_id
            if resolved_profile == PROFILE_REASONING or _effort == "HIGH":
                mode = "thinking"
            elif resolved_profile == PROFILE_CODE:
                mode = "code"
            else:
                mode = "normal"
            pipeline = "code" if resolved_profile == PROFILE_CODE else "chat"
            try:
                context = rag_service.build_context(
                    query=rag_query,
                    db=db,
                    mode=mode,
                    pipeline=pipeline,
                    session_id=contract.session_id,
                )
                if context:
                    if dynamic_budget_active:
                        rem = _remaining_opt_chars()
                        if rem > 0:
                            context = _trim_preserving_units(context, rem)
                            if context:
                                system_prompt = f"{system_prompt}\n\n{context}"
                    else:
                        system_prompt = f"{system_prompt}\n\n{context}"
            except Exception:
                pass

        # 10.5 Optional Graph Layer (Fail-Safe, Bounded, Post-RAG)
        graph_used = False
        graph_entities_count = 0
        graph_relationships_count = 0
        graph_activation_reason: Optional[str] = None
        graph_enabled = False

        if graph_provider is not None and not trivial_turn:
            try:
                graph_enabled = graph_provider.is_available()
            except Exception as avail_err:
                logger.warning(f"[GRAPH-LAYER] Error checking provider availability: {avail_err}")
                graph_enabled = False
        elif trivial_turn:
            graph_activation_reason = "Skipped: trivial turn"

        if graph_enabled:
            try:
                from api.project_models import ProjectChat
                from runtime.graph.trigger import GraphTrigger
                from runtime.graph.contracts import GraphQuery
                from runtime.graph.formatter import RelationalContextFormatter
                import inspect

                # 1. Resolve project_id from session
                chat_proj = db.query(ProjectChat).filter(
                    ProjectChat.session_id == contract.session_id
                ).first()
                project_id = chat_proj.project_id if chat_proj else None

                if not project_id:
                    graph_activation_reason = "No project associated with active session"
                    logger.debug(f"[GRAPH-LAYER] {graph_activation_reason} (session_id={contract.session_id})")
                else:
                    # 2. Evaluate GraphTrigger deterministically with domain=None
                    trigger = GraphTrigger()
                    trigger_decision = trigger.evaluate(query=rag_query, domain=None)
                    graph_activation_reason = trigger_decision.reason

                    if trigger_decision.needed:
                        # 3. Char budget check BEFORE formatting/injection
                        separator_cost = 2  # '\n\n'
                        remaining_budget = char_budget - len(system_prompt) - separator_cost

                        if remaining_budget <= 0:
                            logger.warning(
                                f"[GRAPH-LAYER] Remaining char budget exhausted ({remaining_budget} <= 0). "
                                "Graph context omitted."
                            )
                            graph_activation_reason = "Exceeded char_budget prior to graph injection"
                        else:
                            # 4. Construct GraphQuery (project_id, query, domain=None)
                            g_query = GraphQuery(
                                project_id=project_id,
                                query=rag_query,
                                domain=None,
                            )

                            # 5. Invoke provider with signature inspection
                            query_sig = inspect.signature(graph_provider.query)
                            if "db" in query_sig.parameters:
                                g_result = graph_provider.query(g_query, db=db)
                            else:
                                g_result = graph_provider.query(g_query)

                            # 6. Format bounded relational context
                            if g_result and g_result.graph_available:
                                formatter = RelationalContextFormatter(max_chars=remaining_budget)
                                graph_block = formatter.format(g_result)

                                if graph_block:
                                    system_prompt = f"{system_prompt}\n\n{graph_block}"
                                    graph_used = True
                                    graph_entities_count = len(g_result.entities)
                                    graph_relationships_count = len(g_result.relationships)
            except Exception as graph_err:
                logger.warning(f"[GRAPH-LAYER] Graph integration failed (degrading to RAG-only): {graph_err}", exc_info=True)
                graph_used = False

        # 11. Localize Headers
        if lang == "ES":
            if "## RUNTIME CONTEXT" in system_prompt:
                system_prompt = system_prompt.replace("## RUNTIME CONTEXT", "## CONTEXTO")
            if "## Working Memory" in system_prompt:
                system_prompt = system_prompt.replace("## Working Memory", "## MEMORIA ACTIVA")
            if "## CONTEXT FROM DOCUMENTS" in system_prompt:
                system_prompt = system_prompt.replace("## CONTEXT FROM DOCUMENTS", "## DOCUMENTOS")
            elif "## RESEARCH CONTEXT" in system_prompt:
                system_prompt = system_prompt.replace("## RESEARCH CONTEXT", "## DOCUMENTOS")

        # 12. Limit checking
        char_count = len(system_prompt)
        if char_count > char_budget:
            system_prompt = system_prompt[:char_budget]
            char_count = len(system_prompt)

        return ContextManifest(
            contract_id=contract.request_id,
            active_skill=resolved_skill,
            workflow_state=predicted_wf,
            suggested_skills=suggested,
            rag_enabled=enable_rag and (rag_service is not None),
            rag_query=rag_query if enable_rag else None,
            rag_hits=[],
            memory_variables_count=memory_vars_cnt,
            memory_tasks_count=memory_tasks_cnt,
            memory_observations_count=memory_obs_cnt,
            char_budget=char_budget,
            char_count=char_count,
            system_prompt_snapshot=system_prompt,
            prompt_family=prompt_family,
            resolved_profile=resolved_profile,
            reasoning_effort=_effort,
            continuity_decision=decision,
            capability_gate_open=capability_gate_open,
            graph_enabled=graph_enabled,
            graph_used=graph_used,
            graph_entities_count=graph_entities_count,
            graph_relationships_count=graph_relationships_count,
            graph_activation_reason=graph_activation_reason,
        )

    def build_runtime_context_block(self, state: WorkflowState, active_skill: Optional[str]) -> str:
        lines = ["## RUNTIME CONTEXT"]

        # Only inject objective if it was explicitly declared by the user (not a generic heuristic)
        if state.objective:
            is_generic = (
                state.objective == f"Resolve {active_skill} task"
                or state.objective == f"Resolve {state.active_skill} task"
                or "workflow" in state.objective.lower()
                or state.objective == active_skill
                or state.objective == state.active_skill
            )
            if not is_generic:
                lines.append(f"Active objective: {state.objective}")

        # current_phase / current_focus are excluded by default to avoid prompt pollution

        if active_skill:
            lines.append(f"Active skill: {active_skill}")

        if len(lines) <= 1:
            return ""

        return "\n".join(lines).strip()

    @staticmethod
    def resolve_cognitive_profile(
        explicit_override: Optional[str] = None,
        skill_prompt_family: Optional[str] = None,
        user_message: Optional[str] = None,
    ) -> str:
        """Deterministic cognitive profile resolver (Phase 1.4B).

        Delegates to the pure function in profiles.py.
        Controls HOW the model behaves — NEVER which physical model to load.

        Args:
            explicit_override: Value of request.profile (AUTO/BALANCED/CREATIVE/CODE).
            skill_prompt_family: Prompt family from active Skill manifest, if any.
            user_message: Optional user message content to detect coding constructs.

        Returns:
            One of: 'BALANCED', 'CREATIVE', 'CODE'
        """
        return _resolve_profile_fn(
            explicit_override=explicit_override,
            skill_prompt_family=skill_prompt_family,
            user_message=user_message,
        )

    @staticmethod
    def resolve_profile(
        explicit_override: Optional[str] = None,
        skill_prompt_family: Optional[str] = None,
        user_message: Optional[str] = None,
    ) -> str:
        """Single source of truth for profile resolution — shared by API and UI paths.

        Alias for resolve_cognitive_profile(), satisfying the R19 API/UI contract
        that both surfaces must invoke the same deterministic hierarchy.

        Args:
            explicit_override: Value of request.profile (AUTO/BALANCED/CREATIVE/CODE).
            skill_prompt_family: Prompt family from active Skill manifest, if any.
            user_message: Optional user message content to detect coding constructs.

        Returns:
            One of: 'BALANCED', 'CREATIVE', 'CODE'
        """
        return PureCoordinator.resolve_cognitive_profile(
            explicit_override=explicit_override,
            skill_prompt_family=skill_prompt_family,
            user_message=user_message,
        )
