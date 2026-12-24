import importlib
from runtime.capabilities.base import BaseCapability
from runtime.capabilities.models import CapabilityStatus

class DocumentsCapability(BaseCapability):
    id = "documents"
    name = "Document Parsing"
    description = "Extract and parse plain text, PDF, DOCX, and XLSX/XLSM files"
    category = "documents"
    version = "1.0.0"
    scopes = ["documents.read", "documents.write"]
    actions = {
        "read": "Read and parse document content",
        "write": "Write or update document content"
    }
    approval_required_actions = []

    def check(self, settings, app_state=None) -> CapabilityStatus:
        missing = []
        for pkg in ["pypdf", "docx", "openpyxl"]:
            try:
                importlib.import_module(pkg)
            except ImportError:
                missing.append(pkg)

        available = len(missing) == 0
        reason = None
        if not available:
            reason = f"Missing Python libraries: {', '.join(missing)}"

        # Check user config override (defaults to True)
        enabled = available
        if hasattr(settings, "capability_overrides"):
            enabled = settings.capability_overrides.get(self.id, True) and available
        else:
            enabled = available

        return CapabilityStatus(
            id=self.id,
            name=self.name,
            description=self.description,
            category=self.category,
            version=self.version,
            available=available,
            enabled=enabled,
            provider="python-docx/pypdf/openpyxl",
            status="healthy" if available else "offline",
            reason=reason,
            scopes=self.scopes
        )

    async def execute(self, action: str, params: dict, context: dict | None = None) -> dict:
        import os
        if action != "read":
            return {
                "success": False,
                "capability": self.id,
                "action": action,
                "output": f"[Error: Action '{action}' is not enabled (read-only capability). Supported: read]",
            }
        params = params if isinstance(params, dict) else {}
        rel_path = str(params.get("file_path") or params.get("document_id") or "").strip()
        if not rel_path:
            return {
                "success": False,
                "capability": self.id,
                "action": action,
                "output": "[Error: Missing required parameter 'file_path' or 'document_id']",
            }
        try:
            from config.settings import get_settings
            from api.document_parser import parse_document
            settings = get_settings()
            base_dir = os.path.realpath(settings.uploads_dir)
            candidate = os.path.realpath(os.path.join(base_dir, os.path.basename(rel_path)))
            if os.path.commonpath([base_dir, candidate]) != base_dir:
                return {
                    "success": False,
                    "capability": self.id,
                    "action": action,
                    "output": "[Error: Access denied — path outside uploads directory]",
                }
            if not os.path.isfile(candidate):
                rag_candidate = os.path.realpath(os.path.join(base_dir, "rag", os.path.basename(rel_path)))
                if os.path.commonpath([base_dir, rag_candidate]) == base_dir and os.path.isfile(rag_candidate):
                    candidate = rag_candidate
                else:
                    return {
                        "success": False,
                        "capability": self.id,
                        "action": action,
                        "output": f"[Error: Document not found: {os.path.basename(rel_path)}]",
                    }
            max_chars = max(256, min(12000, int(params.get("max_chars", 4000))))
            with open(candidate, "rb") as f:
                raw_bytes = f.read()
            parsed = parse_document(os.path.basename(candidate), raw_bytes)
            text = parsed if isinstance(parsed, str) else str(parsed)
            if len(text) > max_chars:
                text = text[:max_chars] + "\n...[truncated]"
            return {
                "success": True,
                "capability": self.id,
                "action": action,
                "output": text,
            }
        except Exception as e:
            return {
                "success": False,
                "capability": self.id,
                "action": action,
                "output": f"[Error: Failed to read document: {e}]",
            }
