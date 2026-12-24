"""
AS Code — Pydantic Request/Response Models

OpenAI-compatible API schemas for /v1/chat/completions and /v1/models.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

# ── Cognitive Profiles ─────────────────────────────────────────
CognitiveProfile = Literal["AUTO", "BALANCED", "CREATIVE", "CODE", "REASONING"]
ReasoningEffort = Literal["NORMAL", "HIGH"]


# ── Request Models ─────────────────────────────────────────────


class ChatMessage(BaseModel):
    """A single message in a chat conversation."""
    role: Literal["system", "user", "assistant", "tool"] = "user"
    content: str = ""
    name: Optional[str] = None

    @field_validator("content", mode="before")
    @classmethod
    def normalize_content(cls, v: Any) -> str:
        """Accepts either a string or a list of text blocks (e.g. from Cline/OpenAI multimodal),
        normalizing to a single plain string to keep internal Core representations invariant.
        """
        if isinstance(v, str):
            return v
        if isinstance(v, list):
            parts = []
            for item in v:
                if isinstance(item, dict):
                    if item.get("type") == "text" and "text" in item:
                        parts.append(str(item["text"]))
                    elif "text" in item:
                        parts.append(str(item["text"]))
                elif isinstance(item, str):
                    parts.append(item)
            return "\n".join(parts)
        return str(v) if v is not None else ""


class ChatCompletionRequest(BaseModel):
    """OpenAI-compatible chat completion request."""
    model: str = Field(
        default="auto",
        description="Physical model ID or 'auto' (retain current resident model)",
    )
    profile: Optional[CognitiveProfile] = Field(
        default="AUTO",
        description="Cognitive profile: AUTO | BALANCED | CREATIVE | CODE | REASONING. Controls behavior, NOT physical model.",
    )
    reasoning_effort: Optional[ReasoningEffort] = Field(
        default="NORMAL",
        description="Independent reasoning effort: NORMAL | HIGH. Does NOT change preset or physical model.",
    )
    preset: Optional[str] = Field(
        default=None,
        description="Optional runtime preset override: PRECISE | BALANCED | CREATIVE",
    )
    messages: list[ChatMessage] = Field(
        default_factory=list,
        description="Conversation messages",
    )
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    temperature_source: Optional[str] = Field(
        default=None,
        description="Origin of temperature: 'preset' | 'explicit' | None (legacy)",
    )
    max_tokens: int = Field(default=1024, ge=1, le=8192)
    max_tokens_source: Optional[str] = Field(
        default=None,
        description="Origin of max_tokens: 'preset' | 'explicit' | None (legacy)",
    )
    top_p: float = Field(default=1.0, ge=0.0, le=1.0)
    top_k: int = Field(default=40, ge=1)
    stream: bool = Field(default=False)
    stop: Optional[list[str]] = Field(default=None)

    # Extension: request tracking
    request_id: Optional[str] = None

    def get_request_id(self) -> str:
        return self.request_id or f"req_{uuid.uuid4().hex[:12]}"

    def get_last_user_message(self) -> str:
        """Extract the last user message for routing."""
        for msg in reversed(self.messages):
            if msg.role == "user":
                return msg.content
        return ""

    def build_prompt(self) -> str:
        """Build a single prompt string from messages.
        Used by CLI-based providers that don't support multi-turn natively."""
        parts = []
        for msg in self.messages:
            if msg.role == "system":
                parts.append(f"System: {msg.content}")
            elif msg.role == "user":
                parts.append(f"User: {msg.content}")
            elif msg.role == "assistant":
                parts.append(f"Assistant: {msg.content}")
            elif msg.role == "tool":
                parts.append(f"Tool Output ({msg.name or 'unknown'}): {msg.content}")
        parts.append("Assistant:")
        return "\n\n".join(parts)


# ── Response Models ────────────────────────────────────────────


class ChatCompletionChoice(BaseModel):
    """A single completion choice."""
    index: int = 0
    message: ChatMessage = Field(default_factory=lambda: ChatMessage(role="assistant"))
    finish_reason: Optional[str] = None


class UsageInfo(BaseModel):
    """Token usage information."""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ChatCompletionResponse(BaseModel):
    """OpenAI-compatible chat completion response."""
    id: str = Field(default_factory=lambda: f"chatcmpl-{uuid.uuid4().hex[:12]}")
    object: str = "chat.completion"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str = ""
    choices: list[ChatCompletionChoice] = Field(default_factory=list)
    usage: UsageInfo = Field(default_factory=UsageInfo)

    # AS Code extensions
    provider: Optional[str] = None
    tokens_per_sec: Optional[float] = None
    latency_ms: Optional[float] = None


# ── Streaming Models ───────────────────────────────────────────


class DeltaContent(BaseModel):
    """Delta content for streaming responses."""
    role: Optional[str] = None
    content: Optional[str] = None
    reasoning_content: Optional[str] = None


class StreamChoice(BaseModel):
    """A streaming choice."""
    index: int = 0
    delta: DeltaContent = Field(default_factory=DeltaContent)
    finish_reason: Optional[str] = None


class ChatCompletionChunk(BaseModel):
    """OpenAI-compatible streaming chunk."""
    id: str = ""
    object: str = "chat.completion.chunk"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str = ""
    choices: list[StreamChoice] = Field(default_factory=list)


# ── Model List Models ─────────────────────────────────────────


class ModelInfo(BaseModel):
    """Model information for /v1/models (backward-compatible extension)."""
    id: str
    object: str = "model"
    created: int = Field(default_factory=lambda: int(time.time()))
    owned_by: str = "as-code"
    provider: Optional[str] = None
    context_size: Optional[int] = None
    supports_thinking: bool = False
    declared_capabilities: list[str] = Field(default_factory=list)
    measured_metrics: Optional[dict[str, Any]] = None


class ModelListResponse(BaseModel):
    """Response for GET /v1/models."""
    object: str = "list"
    data: list[ModelInfo] = Field(default_factory=list)


# ── Status Models ──────────────────────────────────────────────


class StatusResponse(BaseModel):
    """Response for GET /v1/status (AS Code extension)."""
    # Control plane state: what the user chose
    selected_model: Optional[str] = None
    # Runtime state: what the engine actually has active
    active_model: Optional[str] = None
    active_physical_model: Optional[str] = None
    active_provider: Optional[str] = None
    hardware_tier: str = "unknown"
    ram_available_mb: int = 0
    gpu: dict[str, Any] = Field(default_factory=dict)
    provider: dict[str, Any] = Field(default_factory=dict)
    registered_models: list[str] = Field(default_factory=list)

