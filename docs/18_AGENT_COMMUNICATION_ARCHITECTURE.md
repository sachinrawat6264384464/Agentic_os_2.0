# 18 — Advanced Agent Communication Architecture

> **Implementation Status:** **Planned (Phase P1 & P4)** — No runtime code exists yet in `d:\agents_os_2.0`. This specification extends Base Doc 4 (Agent Architecture) and Doc 8 (Database Architecture).

## 1. Architectural Principles

All communication across the **9 Core Agents** (`mgr_central` + 8 department agents) and any **future dynamically created agents** follows a **hub-and-spoke, Manager-mediated model**:

1. **Manager-to-Agent (`mgr_central → dept_*`):** Manager dispatches typed `TaskEnvelope` / `TaskAssignment` contracts via `arq` (Redis queue) or in-process LangGraph sub-graph invocation, persisted in PostgreSQL (`tasks`, `agent_messages`).
2. **Agent-to-Agent Assistance (Handoff):** Agents **never** call sibling agents directly in uncontrolled chatter. An agent emits an `AgentHandoffRequest` to `mgr_central`, which validates depth (`handoff_depth <= 3`), cycle detection (`visited_agents`), budget, and permissions before routing to the target agent.
3. **Shared Context & Intermediate Results:**
   - Small structured outputs (`<= 32 KB`) live inside `TaskEnvelope.inputs` / `AgentResult.output` (PostgreSQL `jsonb`).
   - Larger artifacts (crawled pages, research dossiers, diffs) are written to `research_reports` / scoped workspace files and passed by **URI/ID reference** (`artifact_refs`), preventing prompt bloat on 8 GB RAM local Ollama models.
4. **Execution Updates & Async Communication:**
   - Agents emit `AgentStatusUpdate` events into Redis Pub/Sub (`channel:events:task:{task_id}`) and persist milestones in `execution_logs`.
   - Long-running tasks run asynchronously via `arq` workers or `n8n` webhook + callback (`WorkflowEvent`).
5. **Parallel, Sequential & Dependent Execution:**
   - LangGraph `Send()` / `asyncio.gather` (bounded by `MAX_CONCURRENT_LOCAL_LLM_CALLS=1` for Ollama inference, while network/I/O tools run concurrently) handles parallel subtasks.
   - `task_dependencies(task_id, depends_on_id)` enforces DAG ordering; a dependent task remains in `status='queued'` until all upstream dependencies reach `status='completed'`.
6. **Failure Reassignment & Tool/Skill Requests:**
   - On `AgentError`, `mgr_central` evaluates `retry_count < max_retries`; if exhausted or capability-mismatched, Manager transitions to `replan` and reassigns to an alternate agent or requests Owner intervention.
   - If an agent lacks a capability, it returns `needs_clarification` or `AgentHandoffRequest` with `requested_skills` / `requested_tools` — never self-granting permissions.
7. **Loop & Circular Delegation Prevention:**
   - `trace_chain: list[str]` on `TaskEnvelope` blocks revisiting an `(agent_id, normalized_goal_hash)` pair (`max_handoff_depth = 3`).
   - Manager loop enforces `max_iterations = 12`, `max_replans = 3`, and a repeated-action hash detector (identical `(tool_name, args_hash)` twice → force stop).

## 2. Responsibility Matrix (State & Transport)

| Operation | LangGraph State | PostgreSQL | Redis | n8n |
|---|---|---|---|---|
| Manager reasoning loop & checkpoints | Active graph state | `checkpoints` (`langgraph-checkpoint-postgres`) | — | — |
| Durable task, dependency & message log | — | `tasks`, `task_dependencies`, `agent_messages` | — | — |
| Async dispatch queue & worker locks | — | — | `arq:queue`, `lock:task:{id}` | — |
| Real-time status stream to UI | — | — | Pub/Sub `ws:broadcast` | — |
| Idempotency & dedupe (24h TTL) | — | Unique constraints | `idem:{key}` | Passes `idempotency_key` |
| External event triggers & callbacks | — | `workflow_executions` | — | Webhook / Schedule / Callback |

## 3. Event Flow Diagram

```mermaid
sequenceDiagram
    participant Owner
    participant FastAPI
    participant Manager as Manager (LangGraph)
    participant Redis as Redis (arq + Pub/Sub)
    participant PG as PostgreSQL
    participant DeptA as Research Agent
    participant DeptB as SEO Agent
    participant n8n

    Owner->>FastAPI: Chat / Task Request (WS)
    FastAPI->>PG: Insert task (status=planning)
    FastAPI->>Manager: Invoke graph (thread_id)
    Manager->>PG: Insert TaskAssignment + AgentMessage
    Manager->>Redis: Enqueue subtask (arq)
    Redis-->>DeptA: Deliver TaskEnvelope
    DeptA->>Redis: Publish AgentStatusUpdate (running, 30%)
    Redis-->>FastAPI: Forward to UI WS
    DeptA->>Manager: AgentHandoffRequest (needs DeptB SEO check)
    Manager->>Manager: Check depth<=3 & no cycle
    Manager->>PG: Insert child task + dependency
    Manager->>Redis: Enqueue DeptB task
    Redis-->>DeptB: Deliver TaskEnvelope
    DeptB->>n8n: Trigger WF-SEO-01 (HMAC + idempotency_key)
    n8n-->>FastAPI: POST /api/v1/events/workflow-result (WorkflowEvent)
    FastAPI->>PG: Persist WorkflowEvent & wake Manager
    DeptB-->>Manager: AgentResult (completed)
    Manager->>Manager: Evaluate & Synthesize
    Manager->>PG: Update parent task (completed)
    Manager-->>Owner: Final Report + Voice/Notification
```

## 4. Standardized Pydantic v2 Schemas & JSON Examples

```python
from datetime import datetime
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, Field

class AgentMessage(BaseModel):
    message_id: UUID
    correlation_id: UUID
    task_id: UUID
    sender_id: str
    recipient_id: str
    message_type: Literal[
        "task_assignment", "status_update", "handoff_request",
        "result", "error", "approval_request", "workflow_event"
    ]
    payload: dict[str, Any]
    created_at: datetime

class TaskEnvelope(BaseModel):
    task_id: UUID
    parent_id: UUID | None = None
    correlation_id: UUID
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
    assignment_id: UUID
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
    timestamp: datetime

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
        "llm_timeout", "tool_denied", "validation_failed",
        "dependency_failed", "budget_exceeded", "external_api_error"
    ]
    message: str
    recoverable: bool
    retry_attempt: int
    suggested_action: Literal["retry", "reassign", "escalate_owner", "abort"]

class AgentResult(BaseModel):
    task_id: UUID
    agent_id: str
    status: Literal["completed", "failed", "needs_approval", "needs_clarification"]
    output: dict[str, Any] = Field(default_factory=dict)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    artifact_refs: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)

class ApprovalRequest(BaseModel):
    approval_id: UUID
    task_id: UUID
    agent_id: str
    action_type: Literal[
        "send_email", "send_whatsapp", "delete_data", "publish_content",
        "activate_agent", "install_skill", "add_mcp_server", "prod_deploy"
    ]
    summary: str
    payload_preview: dict[str, Any]
    payload_hash: str
    expires_at: datetime

class WorkflowEvent(BaseModel):
    event_id: UUID
    idempotency_key: str
    workflow_id: str
    execution_id: str
    task_id: UUID | None = None
    event_type: str
    status: Literal["started", "completed", "failed"]
    payload: dict[str, Any]
    received_at: datetime
```

### Concrete JSON Examples

**1. `TaskAssignment`:**
```json
{
  "assignment_id": "9f12c0a1-1111-4b22-9c33-000000000001",
  "envelope": {
    "task_id": "a1b2c3d4-0000-4000-8000-000000000101",
    "parent_id": "a1b2c3d4-0000-4000-8000-000000000100",
    "correlation_id": "c0rrelat-0000-4000-8000-000000000999",
    "department": "research",
    "assigned_agent_id": "dept_research",
    "description": "Compare top 3 local LLM agent frameworks for Windows 8GB RAM.",
    "priority": "normal",
    "deadline": "2026-12-03T10:00:00Z",
    "inputs": {"language": "hinglish", "max_sources": 5},
    "artifact_refs": [],
    "constraints": {"max_tokens": 2048, "no_fabricated_metrics": true},
    "trace_chain": ["mgr_central"],
    "handoff_depth": 1,
    "requires_approval": false
  },
  "selected_skills": ["web_research", "source_verification", "report_generation"],
  "allowed_mcp_tools": ["fetch.get_url"],
  "max_steps": 6,
  "timeout_s": 180,
  "max_cost_usd": 0.0
}
```

**2. `AgentStatusUpdate`:**
```json
{
  "task_id": "a1b2c3d4-0000-4000-8000-000000000101",
  "agent_id": "dept_research",
  "state": "running",
  "progress_pct": 45,
  "current_step": "Verifying primary documentation dates",
  "active_skill": "source_verification",
  "active_tool": "fetch.get_url",
  "timestamp": "2026-12-02T18:20:05Z"
}
```

**3. `AgentHandoffRequest`:**
```json
{
  "task_id": "a1b2c3d4-0000-4000-8000-000000000101",
  "from_agent_id": "dept_seo",
  "target_department": "keyword",
  "reason": "Need search intent clustering for the 15 landing page URLs audited.",
  "requested_skills": ["keyword_research"],
  "requested_tools": [],
  "shared_context": {"domain": "example.com", "urls_count": 15},
  "artifact_refs": ["artifact://seo/audit-2026-12-02.json"]
}
```

**4. `AgentError`:**
```json
{
  "task_id": "a1b2c3d4-0000-4000-8000-000000000101",
  "agent_id": "dept_keyword",
  "error_code": "external_api_error",
  "message": "Keyword provider returned HTTP 429 rate limit.",
  "recoverable": true,
  "retry_attempt": 2,
  "suggested_action": "retry"
}
```

**5. `AgentResult`:**
```json
{
  "task_id": "a1b2c3d4-0000-4000-8000-000000000101",
  "agent_id": "dept_research",
  "status": "completed",
  "output": {"summary": "LangGraph + Ollama 3B works sequentially under 8GB RAM."},
  "sources": [{"url": "https://langchain-ai.github.io/langgraph/", "checked_at": "2026-12-02"}],
  "metrics": {"duration_ms": 14200, "llm_provider": "ollama", "tokens_out": 412},
  "artifact_refs": ["report://res/2026-12-02-001"],
  "errors": []
}
```

**6. `ApprovalRequest`:**
```json
{
  "approval_id": "a99r0va1-0000-4000-8000-000000000777",
  "task_id": "a1b2c3d4-0000-4000-8000-000000000202",
  "agent_id": "dept_email",
  "action_type": "send_email",
  "summary": "Send follow-up reply to client@acme.com regarding Q4 proposal.",
  "payload_preview": {"to": "client@acme.com", "subject": "Re: Proposal Timeline", "gmail_draft_id": "r-8821"},
  "payload_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "expires_at": "2026-12-03T18:20:00Z"
}
```

**7. `WorkflowEvent`:**
```json
{
  "event_id": "e1e2e3e4-0000-4000-8000-000000000333",
  "idempotency_key": "wf-eml-01:gmail-msg-192a8f:v1",
  "workflow_id": "WF-EML-01",
  "execution_id": "n8n-exec-4410",
  "task_id": null,
  "event_type": "email.received",
  "status": "completed",
  "payload": {"gmail_message_id": "192a8f", "sender": "lead@client.com", "priority": "high"},
  "received_at": "2026-12-02T18:25:00Z"
}
```

**8. `AgentMessage` (Envelope Wrapper):**
```json
{
  "message_id": "m1111111-0000-4000-8000-000000000001",
  "correlation_id": "c0rrelat-0000-4000-8000-000000000999",
  "task_id": "a1b2c3d4-0000-4000-8000-000000000101",
  "sender_id": "mgr_central",
  "recipient_id": "dept_research",
  "message_type": "task_assignment",
  "payload": {"assignment_id": "9f12c0a1-1111-4b22-9c33-000000000001"},
  "created_at": "2026-12-02T18:19:50Z"
}
```
