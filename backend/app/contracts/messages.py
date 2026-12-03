"""Standardized Pydantic v2 contracts for inter-agent communication (Doc 18)."""

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class AgentMessage(BaseModel):
    message_id: UUID = Field(default_factory=uuid4)
    correlation_id: UUID
    task_id: UUID
    sender_id: str
    recipient_id: str
    message_type: Literal[
        "task_assignment",
        "status_update",
        "handoff_request",
        "result",
        "error",
        "approval_request",
        "workflow_event",
    ]
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class TaskEnvelope(BaseModel):
    task_id: UUID = Field(default_factory=uuid4)
    parent_id: UUID | None = None
    correlation_id: UUID = Field(default_factory=uuid4)
    department: str
    assigned_agent_id: str
    description: str
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    deadline: datetime | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)
    artifact_refs: list[str] = Field(default_factory=list)
    constraints: dict[str, Any] = Field(default_factory=dict)
    trace_chain: list[str] = Field(default_factory=list)
    handoff_depth: int = 0
    requires_approval: bool = False


class TaskAssignment(BaseModel):
    assignment_id: UUID = Field(default_factory=uuid4)
    envelope: TaskEnvelope
    selected_skills: list[str] = Field(default_factory=list)
    allowed_mcp_tools: list[str] = Field(default_factory=list)
    max_steps: int = 8
    timeout_s: int = 180
    max_cost_usd: float = 0.25


class AgentStatusUpdate(BaseModel):
    task_id: UUID
    agent_id: str
    state: Literal["queued", "running", "waiting_approval", "waiting_external", "retrying"]
    progress_pct: int = Field(ge=0, le=100)
    current_step: str
    active_skill: str | None = None
    active_tool: str | None = None
    timestamp: datetime = Field(default_factory=utc_now)


class AgentHandoffRequest(BaseModel):
    task_id: UUID
    from_agent_id: str
    target_department: str
    reason: str
    requested_skills: list[str] = Field(default_factory=list)
    requested_tools: list[str] = Field(default_factory=list)
    shared_context: dict[str, Any] = Field(default_factory=dict)
    artifact_refs: list[str] = Field(default_factory=list)


class AgentError(BaseModel):
    task_id: UUID
    agent_id: str
    error_code: Literal[
        "llm_timeout",
        "tool_denied",
        "validation_failed",
        "dependency_failed",
        "budget_exceeded",
        "external_api_error",
    ]
    message: str
    recoverable: bool = True
    retry_attempt: int = 0
    suggested_action: Literal["retry", "reassign", "escalate_owner", "abort"] = "retry"


class AgentResult(BaseModel):
    task_id: UUID
    agent_id: str = "unknown"
    status: Literal["completed", "failed", "needs_approval", "needs_clarification"]
    output: dict[str, Any] = Field(default_factory=dict)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    artifact_refs: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class ApprovalRequest(BaseModel):
    approval_id: UUID = Field(default_factory=uuid4)
    task_id: UUID
    agent_id: str
    action_type: Literal[
        "send_email",
        "publish_linkedin_post",
        "delete_data",
        "publish_content",
        "activate_agent",
        "install_skill",
        "add_mcp_server",
        "prod_deploy",
    ]
    summary: str
    payload_preview: dict[str, Any] = Field(default_factory=dict)
    payload_hash: str
    expires_at: datetime


class WorkflowEvent(BaseModel):
    event_id: UUID = Field(default_factory=uuid4)
    idempotency_key: str
    workflow_id: str
    execution_id: str
    task_id: UUID | None = None
    event_type: str
    status: Literal["started", "completed", "failed"]
    payload: dict[str, Any] = Field(default_factory=dict)
    received_at: datetime = Field(default_factory=utc_now)


class AgentSpec(BaseModel):
    """Declarative specification for static and dynamically generated agents."""

    id: str
    version: str = "1.0.0"
    department: str
    role: str
    status: Literal["draft", "validated", "pending_approval", "active", "paused", "retired"] = "active"
    system_prompt: str
    skills: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    mcp_allowlist: list[str] = Field(default_factory=list)
    permissions: dict[str, Any] = Field(default_factory=dict)
    memory_access: dict[str, list[str]] = Field(default_factory=lambda: {"read": [], "write": []})
    limits: dict[str, Any] = Field(
        default_factory=lambda: {"max_steps": 8, "timeout_s": 180, "max_cost_usd": 0.25}
    )
    retry: dict[str, Any] = Field(default_factory=lambda: {"max": 2, "backoff_s": [10, 30]})
