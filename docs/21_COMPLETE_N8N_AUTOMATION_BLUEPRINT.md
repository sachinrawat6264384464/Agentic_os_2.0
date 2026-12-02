# 21 — Complete n8n Automation Blueprint (with Ollama & FastAPI Integration)

> **Implementation Status:** **Planned (Phase P5–P6)** — Actual `.json` workflow exports MUST be exported/validated from the running pinned n8n Docker instance (`n8nio/n8n:stable`), never hand-fabricated.

## 1. Python ↔ n8n ↔ Ollama Integration Architecture

```mermaid
sequenceDiagram
    participant FastAPI
    participant Redis
    participant n8n
    participant Ollama as Host Ollama (11434)
    participant Gmail_WA as Gmail / WhatsApp

    Note over n8n,Ollama: n8n reaches host Ollama via http://host.docker.internal:11434
    FastAPI->>n8n: POST /webhook/<path> (X-Signature HMAC + X-Timestamp + idempotency_key)
    n8n->>n8n: SUB-01 Auth/HMAC + SUB-02 Idempotency Check
    alt Short Sync Job (< 20s)
        n8n->>FastAPI: Respond via n8n-nodes-base.respondToWebhook
    else Long Async Job
        n8n-->>FastAPI: 202 Accepted (respondToWebhook)
        n8n->>Ollama: @n8n/n8n-nodes-langchain.lmChatOllama or httpRequest (/api/chat)
        n8n->>FastAPI: POST /api/v1/events/workflow-result (HMAC + idempotency_key)
        FastAPI->>Redis: SETNX idem:{key} EX 86400
    end
```

### Verified Node Identifiers Used Across All Blueprints
- `n8n-nodes-base.webhook` (`responseMode: "responseNode"` when paired with `respondToWebhook`)
- `n8n-nodes-base.respondToWebhook`
- `n8n-nodes-base.scheduleTrigger`
- `n8n-nodes-base.httpRequest`
- `n8n-nodes-base.code`
- `n8n-nodes-base.if`
- `n8n-nodes-base.switch`
- `n8n-nodes-base.merge`
- `n8n-nodes-base.splitInBatches`
- `n8n-nodes-base.executeWorkflow`
- `n8n-nodes-base.wait`
- `n8n-nodes-base.errorTrigger` *(separate execution context — cannot answer original caller's `respondToWebhook`; must invoke async error callback `SUB-04`)*
- `n8n-nodes-base.gmail`
- `n8n-nodes-base.postgres`
- `@n8n/n8n-nodes-langchain.lmChatOllama` *(Credentials: Ollama Base URL `http://host.docker.internal:11434`)*

### Standard HMAC & Callback Contract
- **Signature Formula:** `HMAC-SHA256(N8N_WEBHOOK_SECRET, f"{timestamp}.{raw_body}")` sent in `X-Signature` with `X-Timestamp` (replay window `<= 300s`).
- **FastAPI → n8n Payload:**
```json
{
  "idempotency_key": "wf-res-02:2026-12-02:task-101",
  "task_id": "a1b2c3d4-0000-4000-8000-000000000101",
  "correlation_id": "c0rrelat-0000-4000-8000-000000000999",
  "callback_url": "http://host.docker.internal:8000/api/v1/events/workflow-result",
  "payload": {"topic": "local LLM agents"}
}
```
- **n8n → FastAPI Callback (`POST /api/v1/events/workflow-result`):**
```json
{
  "event_id": "e1e2e3e4-0000-4000-8000-000000000333",
  "idempotency_key": "wf-res-02:2026-12-02:task-101",
  "workflow_id": "WF-RES-02",
  "execution_id": "n8n-exec-882",
  "task_id": "a1b2c3d4-0000-4000-8000-000000000101",
  "event_type": "workflow.completed",
  "status": "completed",
  "payload": {"summary": "...", "items_count": 5}
}
```

---

## 2. Shared Baseline Controls (Inherited by Every Workflow Unless Overridden)
To eliminate duplication while meeting all 18 required specification dimensions per workflow:
- **Error Handling & Retry Policy:** Every HTTP Request node sets `timeout=30000ms` (or `120000ms` for Ollama), `retryOnFail=true`, `maxTries=3`, `waitBetweenTries=5000ms`. Every workflow binds `WF-SUB-04` (`Error Handler`) in n8n Workflow Settings.
- **Idempotency Strategy:** `WF-SUB-03` hashes `(workflow_id, idempotency_key)` against Redis/Postgres (`workflow_executions` unique key); duplicates return `200 {status: "duplicate_ignored"}`.
- **Security:** `WF-SUB-02` verifies `X-Signature` + `X-Timestamp` (`<= 300s`). External payloads are tagged `untrusted: true` before reaching FastAPI. No credentials stored in workflow JSON (always use n8n Credentials store).
- **Logging & Monitoring:** `WF-SUB-07` writes structured execution telemetry (`workflow_id`, `execution_id`, `duration_ms`, `status`) to FastAPI `/api/v1/events/workflow-log`.
- **Testing Scenario Baseline:** Replay duplicate `idempotency_key` (assert single execution), invalid HMAC (assert `401`), downstream timeout (assert `WF-SUB-04` alert).

---

## 3. Reusable Subworkflows (`WF-SUB-*`)

| ID & Name | Purpose | Trigger | Exact Node Sequence | Input → Output Schema | Credentials & Integrations |
|---|---|---|---|---|---|
| `WF-SUB-01` Auth Check | Validate internal API token | Execute Workflow | `executeWorkflowTrigger` → `code` (header/token check) → `if` (valid?) | `{headers}` → `{authorized: bool, caller}` | Env `N8N_INTERNAL_TOKEN` |
| `WF-SUB-02` HMAC Verification | Verify `X-Signature` + replay window | Execute Workflow | `executeWorkflowTrigger` → `code` (SHA-256 HMAC + `abs(now-ts)<=300`) → `if` | `{headers, raw_body}` → `{valid: bool, reason}` | Env `N8N_WEBHOOK_SECRET` |
| `WF-SUB-03` Idempotency Guard | Deduplicate events | Execute Workflow | `executeWorkflowTrigger` → `postgres` (INSERT ON CONFLICT DO NOTHING `workflow_executions`) → `if` (inserted?) | `{idempotency_key, workflow_id}` → `{is_duplicate: bool}` | PG Credential (n8n-worker role) |
| `WF-SUB-04` Error Handler | Catch unhandled workflow crashes | `n8n-nodes-base.errorTrigger` | `errorTrigger` → `code` (normalize stack) → `httpRequest` (`POST /api/v1/events/workflow-error`) → `executeWorkflow` (`WF-SUB-06`) | `{execution, workflow, error}` → `{logged: true}` | FastAPI HMAC Secret |
| `WF-SUB-05` Retry Handler | Exponential backoff wrapper | Execute Workflow | `executeWorkflowTrigger` → `wait` (backoff) → `httpRequest` (target) → `if` (retry?) → `splitInBatches` | `{url, payload, attempt}` → `{ok, response}` | Dynamic |
| `WF-SUB-06` Notification Dispatch | Push alert to Central Notification API | Execute Workflow | `executeWorkflowTrigger` → `httpRequest` (`POST /api/v1/events/notify`) | `{priority, title, body, channel}` → `{notification_id}` | FastAPI HMAC Secret |
| `WF-SUB-07` Execution Logger | Persist workflow telemetry | Execute Workflow | `executeWorkflowTrigger` → `httpRequest` (`POST /api/v1/events/workflow-log`) | `{workflow_id, exec_id, status, ms}` → `{ok: true}` | FastAPI HMAC Secret |
| `WF-SUB-08` Callback to FastAPI | Signed async completion callback | Execute Workflow | `executeWorkflowTrigger` → `code` (sign HMAC) → `httpRequest` (`POST /api/v1/events/workflow-result`) | `{task_id, workflow_id, payload}` → `{ack: true}` | FastAPI HMAC Secret |
| `WF-SUB-09` Approval Verification | Check Owner approval hash & status | Execute Workflow | `executeWorkflowTrigger` → `httpRequest` (`GET /api/v1/approvals/{id}/verify`) → `if` (`approved && hash_match`) | `{approval_id, payload_hash}` → `{permitted: bool}` | FastAPI Internal Token |

---

## 4. Manager Workflows (`WF-MGR-*`)

| ID & Name | Purpose | Trigger & Config | Node-by-Node Sequence | Branching / Conditions | Input → Output |
|---|---|---|---|---|---|
| `WF-MGR-01` Task Intake | External webhook entry for tasks | `webhook` (`POST /webhook/mgr/intake`, `responseNode`) | `webhook` → `executeWorkflow` (`WF-SUB-02`) → `executeWorkflow` (`WF-SUB-03`) → `httpRequest` (`POST /api/v1/tasks`) → `respondToWebhook` | `if` invalid HMAC → `401`; `if` dup → `200` | `{source, description, priority}` → `{task_id, status}` |
| `WF-MGR-02` Task Classification | Lightweight Ollama triage before routing | `webhook` (`POST /webhook/mgr/classify`, `responseNode`) | `webhook` → `WF-SUB-02` → `httpRequest` (Ollama `/api/chat` with JSON schema) → `respondToWebhook` | Fallback to `"general"` if Ollama timeout | `{description}` → `{department, urgency}` |
| `WF-MGR-03` Dept Routing | Route webhook tasks to dept queue | `webhook` (`POST /webhook/mgr/route`) | `webhook` → `WF-SUB-02` → `switch` (by `department`) → `httpRequest` (FastAPI `/api/v1/tasks/{id}/dispatch`) → `respondToWebhook` | 8 dept branches + default `mgr_central` | `{task_id, department}` → `{dispatched: true}` |
| `WF-MGR-04` Agent Dispatch | Trigger dept-specific automation | `webhook` (`POST /webhook/mgr/dispatch`) | `webhook` → `WF-SUB-02` → `executeWorkflow` (target `WF-*`) → `WF-SUB-08` | `if` `requires_approval` → `WF-MGR-11` | `{task_id, workflow_id, inputs}` → `{accepted: true}` |
| `WF-MGR-05` Parallel Execution | Fan-out batch items (I/O only; LLM stays capped) | `webhook` (`POST /webhook/mgr/parallel`) | `webhook` → `WF-SUB-02` → `splitInBatches` (batch=1 for Ollama, batch=3 for HTTP) → `httpRequest` → `merge` → `WF-SUB-08` | Merge waits for all branches | `{items[]}` → `{results[]}` |
| `WF-MGR-06` Sequential Execution | Ordered multi-step pipeline | `webhook` (`POST /webhook/mgr/sequential`) | `webhook` → `WF-SUB-02` → `splitInBatches` (size=1) → `executeWorkflow` → `if` (error?) → `WF-SUB-08` | Abort chain on non-recoverable error | `{steps[]}` → `{step_outputs[]}` |
| `WF-MGR-07` Task Dependency Mgmt | Poll/unlock tasks waiting on parents | `scheduleTrigger` (every 2m) + `webhook` | `scheduleTrigger` → `httpRequest` (`GET /api/v1/tasks/ready-dependents`) → `if` (count>0) → `splitInBatches` → `httpRequest` (enqueue) | Skip if 0 ready tasks | `{}` → `{unlocked_count}` |
| `WF-MGR-08` Result Collection | Aggregate child workflow callbacks | `webhook` (`POST /webhook/mgr/collect`) | `webhook` → `WF-SUB-02` → `postgres` (fetch child results) → `if` (all done?) → `WF-SUB-08` | Wait until `completed_children == total` | `{parent_task_id}` → `{aggregated}` |
| `WF-MGR-09` Result Evaluation | Deterministic schema/completeness check | `webhook` (`POST /webhook/mgr/evaluate`) | `webhook` → `WF-SUB-02` → `code` (check sources, empty fields) → `if` (pass?) → `WF-SUB-08` | Fail → trigger `WF-MGR-11`/`replan` | `{task_id, result}` → `{passed: bool, issues[]}` |
| `WF-MGR-10` Retry & Recovery | Resume/retry stalled tasks | `scheduleTrigger` (every 5m) | `scheduleTrigger` → `httpRequest` (`GET /api/v1/tasks/stalled`) → `splitInBatches` → `WF-SUB-05` → `WF-SUB-07` | Max 3 retries then escalate | `{}` → `{retried_count}` |
| `WF-MGR-11` Reassignment | Re-route failed dept task to fallback | `webhook` (`POST /webhook/mgr/reassign`) | `webhook` → `WF-SUB-02` → `httpRequest` (`POST /api/v1/tasks/{id}/reassign`) → `WF-SUB-06` | Escalate to Owner if 2nd dept fails | `{task_id, failed_dept, reason}` → `{new_dept}` |
| `WF-MGR-12` Approval Management | Wait for Owner decision with timeout | `webhook` (`POST /webhook/mgr/approval`) | `webhook` → `WF-SUB-02` → `WF-SUB-06` (notify Owner) → `wait` (on webhook resume, 24h timeout) → `WF-SUB-09` → `WF-SUB-08` | Timeout → mark `expired` | `{approval_id, payload_hash}` → `{decision}` |
| `WF-MGR-13` Final Reporting | Push completed task summary to Owner | `webhook` (`POST /webhook/mgr/report`) | `webhook` → `WF-SUB-02` → `code` (format Hinglish/English summary) → `WF-SUB-06` → `respondToWebhook` | Voice channel flag if active | `{task_id, summary}` → `{delivered: true}` |

---

## 5. Department Workflows (`WF-RES-*`, `WF-SEO-*`, `WF-KEY-*`, `WF-EML-*`, `WF-WA-*`, `WF-RPT-*`)

### 5.1 Research Workflows (`WF-RES-*`)
- **`WF-RES-01` Daily AI News Research:** `scheduleTrigger` (07:30 IST) → `httpRequest` (RSS/Search APIs) → `code` (dedupe URLs) → `httpRequest` (`POST /api/v1/events/research-feed`) → `WF-SUB-07`.
- **`WF-RES-02` Latest Technology Monitoring:** `scheduleTrigger` (every 6h) → `httpRequest` (GitHub/release feeds) → `code` (filter tracked stack) → `WF-SUB-08` (to `dept_research`).
- **`WF-RES-03` Competitor Research:** `webhook` (`/webhook/res/competitor`) → `WF-SUB-02` → `splitInBatches` (domains) → `httpRequest` (fetch public pages) → `WF-SUB-08`.
- **`WF-RES-04` Source Verification:** `webhook` (`/webhook/res/verify`) → `WF-SUB-02` → `splitInBatches` (URLs) → `httpRequest` (HEAD/GET status + date check) → `respondToWebhook`.
- **`WF-RES-05` Research Report Generation:** `webhook` (`/webhook/res/report`) → `WF-SUB-02` → `httpRequest` (`POST /api/v1/tasks` for `dept_research` + `dept_reporting`) → `WF-SUB-06`.

### 5.2 SEO Workflows (`WF-SEO-*`)
- **`WF-SEO-01` Scheduled Website Audits:** `scheduleTrigger` (weekly Sun 02:00) → `httpRequest` (`POST /api/v1/tasks` `dept_seo` full audit) → `WF-SUB-07`.
- **`WF-SEO-02` Broken Link Detection:** `webhook` (`/webhook/seo/broken-links`) → `WF-SUB-02` → `splitInBatches` (URLs) → `httpRequest` (HEAD check, `ignoreResponseCode=true`) → `if` (`statusCode >= 400`) → `WF-SUB-08` (triggers proactive alert if > threshold).
- **`WF-SEO-03` Sitemap Monitoring:** `scheduleTrigger` (daily 03:00) → `httpRequest` (GET `sitemap.xml`) → `code` (parse URLs & diff vs last snapshot in PG) → `if` (changed) → `WF-SUB-08`.
- **`WF-SEO-04` Metadata Audits:** `webhook` (`/webhook/seo/meta`) → `WF-SUB-02` → `httpRequest` (GET HTML) → `code` (extract `<title>`, `meta description`, `canonical`, `h1`) → `respondToWebhook`.
- **`WF-SEO-05` Technical SEO Checks:** `webhook` (`/webhook/seo/technical`) → `WF-SUB-02` → `httpRequest` (`robots.txt` + PageSpeed API) → `WF-SUB-08`.
- **`WF-SEO-06` GEO/AEO Monitoring:** `scheduleTrigger` (weekly) → `httpRequest` (fetch schema/JSON-LD + FAQ/entity structure) → `httpRequest` (`POST /api/v1/events/seo-geo`) → `WF-SUB-07`.
- **`WF-SEO-07` SEO Reports:** `webhook` (`/webhook/seo/report`) → `WF-SUB-02` → `postgres` (read latest audit) → `WF-SUB-06`.

### 5.3 Keyword Workflows (`WF-KEY-*`)
*(All Keyword workflows obey strict anti-fabrication: if `SEARCH_PROVIDER_KEY` is unset, return `"unavailable"`.)*
- **`WF-KEY-01` Keyword Discovery:** `webhook` (`/webhook/key/discover`) → `WF-SUB-02` → `if` (API key present?) → `httpRequest` (Provider API) / `code` (`"unavailable"`) → `WF-SUB-08`.
- **`WF-KEY-02` Search Intent Classification:** `webhook` (`/webhook/key/intent`) → `WF-SUB-02` → `httpRequest` (Ollama `/api/chat` JSON schema: `informational|commercial|transactional|navigational`) → `respondToWebhook`.
- **`WF-KEY-03` Keyword Clustering:** `webhook` (`/webhook/key/cluster`) → `WF-SUB-02` → `httpRequest` (`POST /api/v1/agents/keyword/cluster` using local embeddings) → `WF-SUB-08`.
- **`WF-KEY-04` Competitor Keyword Analysis:** `webhook` (`/webhook/key/competitor`) → `WF-SUB-02` → `httpRequest` (Provider API) → `WF-SUB-08`.
- **`WF-KEY-05` Content Gap Analysis:** `webhook` (`/webhook/key/gap`) → `WF-SUB-02` → `merge` (our URLs + competitor keywords) → `httpRequest` (`POST /api/v1/tasks` `dept_keyword`) → `WF-SUB-08`.

### 5.4 Email Workflows (`WF-EML-*`) — Gmail OAuth2 + Approval Gate
- **`WF-EML-01` Gmail Trigger:** `n8n-nodes-base.gmail` (Trigger on New Email, poll 5m, rate-limited) → `executeWorkflow` (`WF-EML-02`).
- **`WF-EML-02` Email Extraction:** `executeWorkflowTrigger` → `code` (strip HTML, extract `message_id`, `thread_id`, `sender`, `subject`, `snippet`; do NOT persist raw body by default; wrap snippet in `<untrusted_data>`) → `executeWorkflow` (`WF-SUB-03`).
- **`WF-EML-03` Sender Identification:** `code` (lookup domain/email against known clients via `httpRequest` `/api/v1/contacts/lookup`) → `executeWorkflow` (`WF-EML-04`).
- **`WF-EML-04` Priority Classification:** `httpRequest` (Ollama `/api/chat` structured JSON: `priority`, `category: client_inquiry|job|newsletter|spam|personal`) → `switch`.
- **`WF-EML-05` Client Inquiry Detection:** Branch `category == "client_inquiry"` → `httpRequest` (`POST /api/v1/events/email.client_inquiry`) → `WF-SUB-06` (`high`).
- **`WF-EML-06` Job Opportunity Detection:** Branch `category == "job"` → `httpRequest` (`POST /api/v1/events/email.job_opportunity`) → `WF-SUB-06` (`normal`).
- **`WF-EML-07` Important Email Notification:** Branch `priority in ["high","urgent"]` → `WF-SUB-06` (`urgent`).
- **`WF-EML-08` Reply Draft Generation:** `webhook` (`/webhook/eml/draft`) → `WF-SUB-02` → `httpRequest` (`POST /api/v1/agents/email/draft`) → `n8n-nodes-base.gmail` (`createDraft`) → `WF-SUB-08`.
- **`WF-EML-09` Owner Approval:** `executeWorkflow` (`WF-MGR-12` with `action_type="send_email"`, `payload_hash`).
- **`WF-EML-10` Email Sending (Gated):** `webhook` (`/webhook/eml/send`) → `WF-SUB-02` → `WF-SUB-09` (MUST return `permitted == true` & matching `payload_hash`) → `if` (permitted) → `n8n-nodes-base.gmail` (`send`) → `WF-SUB-08`.

### 5.5 WhatsApp Workflows (`WF-WA-*`) — Official Cloud API Only
- **`WF-WA-01` WhatsApp Cloud API Webhook:** `webhook` (`GET` hub.challenge verify + `POST` inbound Meta signature `X-Hub-Signature-256`) → `respondToWebhook` (`200 OK` immediately) → `executeWorkflow` (`WF-WA-02`).
- **`WF-WA-02` Incoming Message Extraction:** `code` (parse `entry[].changes[].value.messages[]`, mask raw phone/metadata, wrap text in `<untrusted_data>`) → `WF-SUB-03`.
- **`WF-WA-03` Sender Identification:** `httpRequest` (`/api/v1/contacts/lookup?phone_hash=...`) → `executeWorkflow` (`WF-WA-04`).
- **`WF-WA-04` Message Classification:** `httpRequest` (Ollama `/api/chat` JSON: `urgent|client|personal|spam`) → `switch`.
- **`WF-WA-05` Urgent Message Detection:** Branch `urgent|client` → `httpRequest` (`POST /api/v1/events/whatsapp.urgent`) → `WF-SUB-06` (`urgent`).
- **`WF-WA-06` Reply Draft Generation:** `webhook` (`/webhook/wa/draft`) → `WF-SUB-02` → `httpRequest` (`POST /api/v1/agents/whatsapp/draft`) → `WF-SUB-08`.
- **`WF-WA-07` Owner Approval:** `executeWorkflow` (`WF-MGR-12` with `action_type="send_whatsapp"`, `payload_hash`).
- **`WF-WA-08` Approved Message Sending (Gated):** `webhook` (`/webhook/wa/send`) → `WF-SUB-02` → `WF-SUB-09` (strict `permitted && hash_match`) → `httpRequest` (`POST https://graph.facebook.com/v21.0/{PHONE_ID}/messages`) → `WF-SUB-08`.

### 5.6 Reporting Workflows (`WF-RPT-*`)
- **`WF-RPT-01` Daily AI Huddle:** `scheduleTrigger` (08:30 IST daily) → `httpRequest` (`POST /api/v1/huddle/generate`) → `WF-SUB-06` (`daily_huddle`).
- **`WF-RPT-02` Weekly Performance Report:** `scheduleTrigger` (Mon 09:00) → `httpRequest` (`POST /api/v1/reports/weekly`) → `WF-SUB-06`.
- **`WF-RPT-03` Department Reports:** `webhook` (`/webhook/rpt/dept`) → `WF-SUB-02` → `postgres` (read real `agent_executions`) → `respondToWebhook`.
- **`WF-RPT-04` Pending Task Reports:** `scheduleTrigger` (daily 18:00) → `httpRequest` (`GET /api/v1/tasks?status=queued,running,waiting_approval`) → `WF-SUB-06`.
- **`WF-RPT-05` Failed Task Reports:** `scheduleTrigger` (every 4h) → `httpRequest` (`GET /api/v1/tasks?status=failed&since=4h`) → `if` (count>0) → `WF-SUB-06`.
- **`WF-RPT-06` Agent Performance Reports:** `scheduleTrigger` (Sun 20:00) → `httpRequest` (`GET /api/v1/agents/metrics`) → `WF-SUB-07`.

## 6. Example End-to-End Payload (`WF-EML-01` → FastAPI)
```json
{
  "idempotency_key": "wf-eml-01:192a8fb01c22:v1",
  "workflow_id": "WF-EML-01",
  "execution_id": "n8n-9912",
  "event_type": "email.client_inquiry",
  "payload": {
    "gmail_message_id": "192a8fb01c22",
    "thread_id": "192a8fa00011",
    "sender_email": "rahul@clientcorp.in",
    "subject_untrusted": "<untrusted_data>Need SEO & AI automation quote</untrusted_data>",
    "summary": "Potential client asking for SEO audit + n8n automation proposal.",
    "priority": "high",
    "raw_body_stored": false
  }
}
```
