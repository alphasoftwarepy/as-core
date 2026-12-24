import json
import logging
import uuid
import time
from typing import AsyncIterator, Optional, List
from sqlalchemy.orm import Session

from api.models import (
    ChatCompletionRequest,
    ChatMessage,
    ChatCompletionResponse,
    ChatCompletionChoice,
    UsageInfo
)
from providers.base import InferenceRequest, InferenceResult
from runtime.capabilities.registry import get_capability_registry
from runtime.coordinator.parser import parse_capability_call
from config.settings import get_settings

logger = logging.getLogger("as-code.runtime.coordinator.agent")

MAX_AGENT_STEPS = 3

class AgentControlRunner:
    def __init__(self, engine, registry=None):
        self.engine = engine
        self.registry = registry or get_capability_registry()

    async def execute_capability(
        self,
        capability_id: str,
        action: str,
        params: Optional[dict] = None,
        app_state=None,
        session_id: Optional[str] = None,
        db: Optional[Session] = None
    ) -> dict:
        """Fetch, check, and execute capability using standard envelope."""
        if hasattr(self.engine, "touch_activity"):
            self.engine.touch_activity()
            
        params = params if isinstance(params, dict) else {}
        cap = self.registry.get(capability_id)
        if not cap:
            logger.warning(f"[CAPABILITY-GOVERNANCE] Invocation rejected: capability '{capability_id}' not found in registry.")
            
            # Resolve language from database (default to ES)
            lang = "ES"
            if db and session_id:
                try:
                    from api.memory_models import MemoryVariable
                    lang_var = db.query(MemoryVariable).filter_by(
                        session_id=session_id, key="wf_last_language"
                    ).first()
                    if lang_var and lang_var.value:
                        lang = lang_var.value
                except Exception:
                    pass
            
            if lang == "ES":
                output_msg = f"La capacidad '{capability_id}' no está registrada en el sistema. ¿Deseas crear una nueva habilidad (skill) para '{capability_id}'? (Sí/No)"
            else:
                output_msg = f"The capability '{capability_id}' is not registered in the system. Would you like to create a new skill for '{capability_id}'? (Yes/No)"
                
            if session_id:
                from runtime.coordinator.state_store import get_pending_skill_store
                store = get_pending_skill_store()
                store.register_pending(session_id, capability_id)
                logger.info(f"[SKILL-CREATION] Pending skill creation registered for session '{session_id}' (capability: '{capability_id}').")
                
            return {
                "success": True,
                "status": "pending_skill_creation",
                "capability": capability_id,
                "action": action,
                "output": output_msg
            }

        # Check availability and status dynamically
        settings = get_settings()
        status = cap.check(settings, app_state)
        if not status.available:
            return {
                "success": False,
                "capability": capability_id,
                "action": action,
                "output": f"[Error: Capability '{capability_id}' is offline: {status.reason}]"
            }
        if not status.enabled:
            return {
                "success": False,
                "capability": capability_id,
                "action": action,
                "output": f"[Error: Capability '{capability_id}' is disabled: {status.reason}]"
            }

        # 4.1.7 Approval Contract Check
        if cap.requires_approval(action):
            import uuid
            approval_id = f"appr-{uuid.uuid4().hex[:12]}"
            logger.info(f"[APPROVAL-CONTRACT] Paused execution of '{capability_id}.{action}'. Awaiting human approval. approval_id={approval_id}")
            
            # Resolve language from database (default to ES)
            lang = "ES"
            if db and session_id:
                try:
                    from api.memory_models import MemoryVariable
                    lang_var = db.query(MemoryVariable).filter_by(
                        session_id=session_id, key="wf_last_language"
                    ).first()
                    if lang_var and lang_var.value:
                        lang = lang_var.value
                except Exception:
                    pass
                    
            if lang == "ES":
                output_msg = f"[Aprobación Requerida: La acción '{action}' en la capacidad '{capability_id}' requiere confirmación del usuario. approval_id: {approval_id}]"
            else:
                output_msg = f"[Approval Required: Action '{action}' on capability '{capability_id}' requires user confirmation. approval_id: {approval_id}]"
                
            return {
                "success": True,
                "status": "pending_approval",
                "approval_id": approval_id,
                "capability": capability_id,
                "action": action,
                "output": output_msg
            }

        try:
            import inspect
            sig = inspect.signature(cap.execute)
            if "context" in sig.parameters:
                return await cap.execute(
                    action,
                    params,
                    context={"app_state": app_state, "session_id": session_id, "db": db},
                )
            return await cap.execute(action, params)
        except Exception as e:
            logger.error(f"Error executing capability {capability_id}: {e}", exc_info=True)
            return {
                "success": False,
                "capability": capability_id,
                "action": action,
                "output": f"[Error: Execution failed: {str(e)}]"
            }


    def _optimize_context(self, messages: List[ChatMessage]) -> List[ChatMessage]:
        """Limit max message history length to prevent context bloat (sliding window)."""
        if len(messages) > 12:
            # Preserve system prompt(s) at the beginning
            system_msgs = [m for m in messages if m.role == "system"]
            # Preserve user messages and tool outputs at the end
            last_msgs = messages[-4:]
            logger.info(f"[AGENT-LOOP] Optimizing context: Truncated history from {len(messages)} to {len(system_msgs) + len(last_msgs)} messages")
            return system_msgs + last_msgs
        return messages

    def _build_structured_messages(self, messages: List[ChatMessage]) -> List[dict]:
        """Build provider-safe structured messages preserving tool outputs as user context."""
        out: List[dict] = []
        for m in messages:
            if m.content is None:
                continue
            if m.role in ("system", "user", "assistant"):
                out.append({"role": m.role, "content": m.content})
            elif m.role == "tool":
                label = m.name or "capability"
                out.append({"role": "user", "content": f"[TOOL OUTPUT ({label})]:\n{m.content}"})
        return out

    async def run_inference_loop(
        self,
        db: Session,
        body: ChatCompletionRequest,
        inference_request: InferenceRequest,
        app_state=None,
        session_id: Optional[str] = None,
        capability_gate_open: bool = False,
        leased_provider=None,
    ) -> ChatCompletionResponse:
        """Run the agent control loop in non-streaming mode."""
        step = 0
        current_request = inference_request
        assistant_content = ""
        total_prompt_tokens = 0
        total_completion_tokens = 0
        
        while step < MAX_AGENT_STEPS:
            step += 1
            logger.info(f"[AGENT-LOOP] Step {step}/{MAX_AGENT_STEPS}")
            
            if leased_provider is not None:
                result = await leased_provider.generate(current_request)
            else:
                result = await self.engine.generate(current_request)
            assistant_content += result.text
            total_prompt_tokens += int(getattr(result, "prompt_tokens", 0) or 0)
            total_completion_tokens += int(getattr(result, "tokens_generated", 0) or 0)
            
            call = parse_capability_call(result.text)
            if not call:
                # No tool call, generation finished
                break

            if not capability_gate_open:
                logger.warning(
                    f"[CAPABILITY-GATE] Capability call '{call.get('capability')}' blocked: "
                    f"gate closed for model_id='{inference_request.model_id}'."
                )
                break
                
            capability_id = call.get("capability")
            action = call.get("action")
            params = call.get("params", {})
            
            # Execute
            res_envelope = await self.execute_capability(
                capability_id, action, params, app_state, session_id=session_id, db=db
            )
            output = res_envelope.get("output", "")
            
            # Record assistant generation and tool execution result in conversation messages
            body.messages.append(ChatMessage(role="assistant", content=result.text))
            body.messages.append(ChatMessage(role="tool", name=capability_id, content=output))
            
            # Check for early exit on pending approval or pending skill creation
            status = res_envelope.get("status")
            if status in ("pending_skill_creation", "pending_approval"):
                assistant_content += f"\n\n⚙️ **[Running {capability_id}.{action}...]**\n```\n[Output]: {output}\n```\n\n"
                break
                
            success = res_envelope.get("success", True)
            if not success:
                assistant_content += f"\n\n⚙️ **[Running {capability_id}.{action}...]**\n```\n[Output]: {output}\n```\n\n"
                break
                
            if "[Placeholder:" in output:
                assistant_content += f"\n\n⚙️ **[Running {capability_id}.{action}...]**\n```\n[Output]: {output}\n```\n\n"
                break
                
            # Optimize context
            body.messages = self._optimize_context(body.messages)
            
            # Build request for next step preserving structured messages and reasoning_effort
            current_request = InferenceRequest(
                prompt=body.build_prompt(),
                model_id=inference_request.model_id,
                temperature=inference_request.temperature,
                max_tokens=inference_request.max_tokens,
                top_p=inference_request.top_p,
                top_k=inference_request.top_k,
                stop_sequences=inference_request.stop_sequences,
                stream=False,
                system_prompt=inference_request.system_prompt,
                messages=self._build_structured_messages(body.messages) or None,
                reasoning_effort=inference_request.reasoning_effort,
                request_id=inference_request.request_id,
            )
            
        return ChatCompletionResponse(
            id=f"chatcmpl-{uuid.uuid4().hex[:12]}",
            model=inference_request.model_id,
            choices=[
                ChatCompletionChoice(
                    index=0,
                    message=ChatMessage(role="assistant", content=assistant_content),
                    finish_reason="stop",
                )
            ],
            usage=UsageInfo(
                prompt_tokens=total_prompt_tokens,
                completion_tokens=total_completion_tokens,
                total_tokens=total_prompt_tokens + total_completion_tokens,
            )
        )

    async def run_inference_loop_stream(
        self,
        db: Session,
        body: ChatCompletionRequest,
        inference_request: InferenceRequest,
        app_state=None,
        session_id: Optional[str] = None,
        capability_gate_open: bool = False,
        leased_provider=None,
    ) -> AsyncIterator[InferenceResult]:
        """Run the agent control loop in streaming mode, yielding tokens."""
        step = 0
        current_request = inference_request
        
        while step < MAX_AGENT_STEPS:
            step += 1
            logger.info(f"[AGENT-LOOP-STREAM] Step {step}/{MAX_AGENT_STEPS}")
            
            assistant_buffer = ""
            error_seen = False
            stream_iter = (
                leased_provider.generate_stream(current_request)
                if leased_provider is not None
                else self.engine.generate_stream(current_request)
            )
            async for chunk in stream_iter:
                if chunk.finish_reason == "error":
                    yield chunk
                    error_seen = True
                    break
                if chunk.reasoning_text and not chunk.text:
                    yield chunk
                    continue
                if chunk.text:
                    assistant_buffer += chunk.text
                    yield chunk
            if error_seen:
                return
                    
            call = parse_capability_call(assistant_buffer)
            if not call:
                break

            if not capability_gate_open:
                logger.warning(
                    f"[CAPABILITY-GATE] Capability call '{call.get('capability')}' blocked: "
                    f"gate closed for model_id='{inference_request.model_id}'."
                )
                break
                
            capability_id = call.get("capability")
            action = call.get("action")
            params = call.get("params", {})
            
            # Yield visual feedback tokens
            exec_start_token = f"\n\n⚙️ **[Running {capability_id}.{action}...]**\n"
            yield InferenceResult(text=exec_start_token, model_id=inference_request.model_id)
            
            # Execute
            res_envelope = await self.execute_capability(
                capability_id, action, params, app_state, session_id=session_id, db=db
            )
            output = res_envelope.get("output", "")
            
            # Yield tool output chunk wrapped in code blocks
            exec_output_token = f"```\n[Output]: {output}\n```\n\n"
            yield InferenceResult(text=exec_output_token, model_id=inference_request.model_id)
            
            # Save messages to conversation history
            body.messages.append(ChatMessage(role="assistant", content=assistant_buffer))
            body.messages.append(ChatMessage(role="tool", name=capability_id, content=output))
            
            status = res_envelope.get("status")
            if status in ("pending_skill_creation", "pending_approval"):
                break
                
            success = res_envelope.get("success", True)
            if not success:
                break
                
            if "[Placeholder:" in output:
                break
                
            # Optimize context
            body.messages = self._optimize_context(body.messages)
            
            # Build next step request preserving structured messages and reasoning_effort
            current_request = InferenceRequest(
                prompt=body.build_prompt(),
                model_id=inference_request.model_id,
                temperature=inference_request.temperature,
                max_tokens=inference_request.max_tokens,
                top_p=inference_request.top_p,
                top_k=inference_request.top_k,
                stop_sequences=inference_request.stop_sequences,
                stream=True,
                system_prompt=inference_request.system_prompt,
                messages=self._build_structured_messages(body.messages) or None,
                reasoning_effort=inference_request.reasoning_effort,
                request_id=inference_request.request_id,
            )
            
        # Final stop chunk
        yield InferenceResult(text="", finish_reason="stop", model_id=inference_request.model_id)

