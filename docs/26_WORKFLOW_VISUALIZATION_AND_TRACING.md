# 26 — Workflow Visualization & Execution Tracing

> **Implementation Status:** **Planned (Phase P1 minimal UI → Phase P4–P9 full trace tree)** — Powers live visibility of all 9 agents, skills, tools, and n8n runs in Next.js.

## 1. Visual Execution Graph Architecture

Every Owner command creates a hierarchical **Execution Trace** (`correlation_id`) rendered as an interactive DAG/tree in the Next.js `/executions` and `/monitoring` views:

```mermaid
flowchart TD
    O["Owner Command / Event"] --> M["Manager Agent (mgr_central)"]
    M --> P["Task Planner (LangGraph)"]
    P --> R["Research Agent (dept_research)"]
    P --> S["SEO Agent (dept_seo)"]
    R --> SK1["Skill: web_research"]
    S --> SK2["Skill: seo_auditing"]
    SK1 --> T1["Tool/MCP: fetch.get_url"]
    SK2 --> N1["n8n Workflow: WF-SEO-02"]
    T1 --> E["Manager Evaluator"]
    N1 --> E
    E --> M2["Manager Final Synthesis"]
    M2 --> ON["Owner Notification + Huddle Record"]
```

## 2. Tracked Trace Span Fields (`workflow_traces` Table)
Each step emits a structured span:
- `trace_id` (`correlation_id`), `span_id`, `parent_span_id`
- `node_type`: `owner | manager | planner | agent | skill | tool | mcp | n8n_workflow | evaluator | approval | notification`
- `entity_id` (e.g. `dept_seo`, `WF-SEO-02`)
- `status`: `queued | running | waiting_approval | retrying | completed | failed | cancelled`
- `started_at`, `ended_at`, `duration_ms`
- `inputs_summary`, `outputs_summary` (truncated/redacted — no secrets)
- `retry_attempt`, `error_message`, `approval_id`

## 3. Real-Time Backend → Frontend Streaming (WebSocket + SSE)

```mermaid
sequenceDiagram
    participant Worker as Agent / arq / n8n Callback
    participant PG as PostgreSQL (workflow_traces)
    participant Redis as Redis Pub/Sub (trace:{correlation_id})
    participant FastAPI as FastAPI WS / SSE Endpoint
    participant NextJS as Next.js Live Trace UI

    Worker->>PG: Insert/Update span row
    Worker->>Redis: PUBLISH trace:{correlation_id} (JSON span event)
    Redis-->>FastAPI: Receive span event
    FastAPI-->>NextJS: Push over WS (/api/v1/ws/traces) or SSE (/api/v1/traces/{id}/stream)
    NextJS->>NextJS: Update AgentActivityPanel & DAG node color/logs
```

- **Protocol Choice:**
  - **WebSocket (`/api/v1/ws/live`):** Multiplexes chat, live `AgentActivityPanel` statuses, and approval badges on one persistent connection.
  - **SSE (`/api/v1/traces/{correlation_id}/stream`):** Lightweight read-only event stream for dedicated trace-inspector tabs (auto-reconnects with `Last-Event-ID`, replaying missed spans from PostgreSQL `workflow_traces`).
- **UI Views Fed:**
  - `AgentActivityPanel` (current agent, task, active skill, active tool)
  - `TaskTree` (parent/subtask dependencies & retry badges)
  - `ApprovalCard` (inline approve/reject directly on the blocked node)
  - Live Execution Log drawer (filterable by `error`, `tool`, `n8n`, `llm`).
