# 27 — Agent Governance, Permissions & Emergency Control System

> **Implementation Status:** **Planned (Phase P1 approval core → Phase P10–P11 full policy engine)** — Enforced at runtime in FastAPI, SkillLoader, MCPClient, and n8n (`WF-SUB-09`), never delegated solely to LLM prompts.

## 1. Centralized Permission Matrix (Default-Deny)

| Capability / Permission | Manager | Research | SEO | Keyword | Email | WhatsApp | Dev | Business | Reporting | Dynamic Agents |
|---|---|---|---|---|---|---|---|---|---|---|
| `fs.workspace.read/write` | Scoped | Scoped | Scoped | Scoped | — | — | Scoped | Scoped | — | Optional Scoped |
| `web.fetch_allowlist` | — | Yes | Yes | Provider only | — | — | Docs only | Yes | — | If approved |
| `db.read_operational` | Yes | Own reports | Own audits | Own data | Metadata | Metadata | — | Own leads | All execution | Own dept only |
| `email.read` / `email.draft` | — | — | — | — | Yes | — | — | — | — | Forbidden |
| `email.send` | — | — | — | — | **Approval** | — | — | — | — | Forbidden |
| `whatsapp.read` / `draft` | — | — | — | — | — | Yes | — | — | — | Forbidden |
| `whatsapp.send` | — | — | — | — | — | **Approval** | — | — | — | Forbidden |
| `github.read` | — | — | — | — | — | — | Yes (RO PAT) | — | — | Forbidden |
| `github.write` / `deploy` | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden |
| `skill.install` / `mcp.add` | **Approval** | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden |
| `agent.activate` | **Approval** | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden | Forbidden |

## 2. Explicit Owner Approval Policy & Payload Integrity

Mandatory `ApprovalRequest` required for **all 9 high-risk action classes**:
1. Sending external messages (Email, WhatsApp, Social posts)
2. Deleting important records/files
3. Publishing content externally
4. Production deployments or infrastructure changes
5. Financial transactions / paid API tier changes
6. Installing external or generated skills
7. Registering or enabling an MCP server
8. Activating a newly created dynamic agent/department
9. High-risk permission policy modifications

### Cryptographic Binding & Expiry
- **Payload Hash:** `payload_hash = sha256(canonical_json(action_type, target, body_or_diff))`.
- **Execution Check:** When the Owner clicks **Approve**, `approvals.status` becomes `approved` with `decided_by` & `decided_at`. At execution time (both in Python and n8n `WF-SUB-09`), the executor recomputes `sha256` of the exact payload about to be sent and verifies:
  1. `approval.status == 'approved'`
  2. `now() < approval.expires_at` (default TTL: `24h`, `1h` for urgent sends)
  3. `recomputed_hash == approval.payload_hash` (blocks TOCTOU tampering).

## 3. Kill Switch, Emergency Stop & Budget Enforcement

```mermaid
flowchart LR
    K1["Owner Clicks: Pause All Agents / Emergency Stop"] --> API["POST /api/v1/governance/emergency-stop"]
    API --> R["Redis: SET system:paused 1 + SET cancel:all 1"]
    API --> PG["PostgreSQL: Update active tasks -> cancelled & audit_log"]
    R --> W["arq Workers & LangGraph Nodes Abort <= 5s"]
    R --> N["n8n WF-SUB-01 / WF-SUB-09 Reject New Dispatches (503)"]
```

- **Kill Switch Granularity:**
  - Single task: `POST /api/v1/tasks/{id}/cancel`
  - Single agent/dept: `POST /api/v1/governance/agents/{id}/pause` (revokes permissions immediately via Redis cache invalidation)
  - Global emergency stop: `POST /api/v1/governance/emergency-stop` (halts all LangGraph runs, `arq` dequeues, and n8n callbacks within `<= 5s`).
- **Budgets & Tool Limits (`agent_budgets` table):**
  - Per-agent daily/monthly token & USD caps (e.g., `max_cost_usd_daily`, `max_tool_calls_per_task`, `max_external_emails_per_day`).
  - Every tool invocation, MCP call, permission change, and approval decision writes an immutable row to `audit_log` (`UPDATE`/`DELETE` revoked at DB role level).
