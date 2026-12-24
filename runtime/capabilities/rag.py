from runtime.capabilities.base import BaseCapability
from runtime.capabilities.models import CapabilityStatus

class RAGCapability(BaseCapability):
    id = "rag"
    name = "RAG Memory"
    description = "NotebookLM-style semantic and keyword search memory over ingested files"
    category = "core"
    version = "1.0.0"
    scopes = ["rag.retrieve", "rag.index"]
    actions = {
        "retrieve": "Query relevant context from ingested documents",
        "index": "Index new files into RAG memory"
    }
    approval_required_actions = []

    def check(self, settings, app_state=None) -> CapabilityStatus:
        enable_rag_mode = getattr(settings, "enable_rag_mode", False)
        
        available = enable_rag_mode
        reason = None
        status = "healthy"

        if not enable_rag_mode:
            available = False
            reason = "RAG mode is disabled globally (ASCODE_ENABLE_RAG_MODE=false)"
            status = "offline"
        elif app_state is not None:
            # Check runtime state
            rag_service = getattr(app_state, "rag_service", None)
            if rag_service is None:
                status = "degraded"
                reason = "RAG service failed to initialize on startup"

        # Check override (defaults to True)
        enabled = available
        if hasattr(settings, "capability_overrides"):
            enabled = enabled and settings.capability_overrides.get(self.id, True)

        return CapabilityStatus(
            id=self.id,
            name=self.name,
            description=self.description,
            category=self.category,
            version=self.version,
            available=available,
            enabled=enabled,
            provider="faiss/sqlite/bge",
            status=status,
            reason=reason,
            scopes=self.scopes
        )

    async def execute(self, action: str, params: dict, context: dict | None = None) -> dict:
        if action != "retrieve":
            return {
                "success": False,
                "capability": self.id,
                "action": action,
                "output": f"[Error: Action '{action}' is not supported by RAGCapability. Supported: retrieve]",
            }
        params = params if isinstance(params, dict) else {}
        query = str(params.get("query") or "").strip()
        if not query:
            return {
                "success": False,
                "capability": self.id,
                "action": action,
                "output": "[Error: Missing required parameter 'query']",
            }
        ctx = context or {}
        session_id = params.get("session_id") or ctx.get("session_id")
        if not session_id:
            return {
                "success": False,
                "capability": self.id,
                "action": action,
                "output": "[Error: Missing required 'session_id' for isolated RAG retrieval]",
            }
        app_state = ctx.get("app_state")
        rag_service = getattr(app_state, "rag_service", None) if app_state is not None else None
        if rag_service is None:
            return {
                "success": False,
                "capability": self.id,
                "action": action,
                "output": "[Error: RAG service is not initialized]",
            }
        db = ctx.get("db")
        owns_db = False
        try:
            if db is None:
                from api.database import get_session
                db = get_session()
                owns_db = True
            top_k = params.get("top_k")
            if top_k is not None:
                top_k = max(1, min(12, int(top_k)))
            result = rag_service.build_context(
                query=query,
                db=db,
                mode=str(params.get("mode") or "normal"),
                pipeline=str(params.get("pipeline") or "chat"),
                top_k=top_k,
                session_id=str(session_id),
            )
            return {
                "success": True,
                "capability": self.id,
                "action": action,
                "output": result or "[No relevant documents found in this session/project]",
            }
        except Exception as e:
            return {
                "success": False,
                "capability": self.id,
                "action": action,
                "output": f"[Error: RAG retrieval failed: {e}]",
            }
        finally:
            if owns_db and db is not None:
                db.close()
