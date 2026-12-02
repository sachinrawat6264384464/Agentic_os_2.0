# 29 — Complete Database & Event Architecture

> **Implementation Status:** **Planned (Alembic migrations incrementally across P1–P10)** — Extends Base Doc 8 without duplicating existing core tables (`users`, `departments`, `agents`, `skills`, `tasks`, `task_dependencies`, `approvals`, `audit_log`, `llm_usage`).

## 1. Storage Engine Split (No Redundant Duplication)

| Store | Data Owned | Why Here |
|---|---|---|
| **PostgreSQL 16/17** | Relational operational state, agent/skill versions, approvals, audit logs, scheduler definitions, huddle snapshots, workflow traces, LangGraph checkpoints | ACID transactions, foreign keys, immutable audit trail |
| **Redis 7** | `arq` job queues, distributed task locks (`lock:task:{id}`), idempotency keys (`idem:*` 24h), rate limits, kill-switch flags (`system:paused`), WS/SSE Pub/Sub | Sub-millisecond coordination without disk churn on 80 GB SSD |
| **Qdrant** | `knowledge` (docs), `research` (reports), `memory_episodic` (session summaries), `skills_index` (discovery) | Semantic vector search with payload filters (`user_id`, `department`, `trust_level`, `enabled`) |

## 2. Entity Relationship Diagram (Core + Extended Entities)

```mermaid
erDiagram
    departments ||--o{ agents : contains
    agents ||--o{ agent_versions : has_versions
    agents ||--|| agent_budgets : governed_by
    agents ||--o{ permission_policies : restricted_by
    tasks ||--o{ tasks : parent_subtasks
    tasks ||--o{ task_dependencies : depends_on
    tasks ||--o{ agent_messages : exchanges
    tasks ||--o{ agent_handoffs : routes
    tasks ||--o{ workflow_traces : traced_by
    tasks ||--o{ approvals : gated_by
    approvals ||--o{ approval_history : audited_by
    skills ||--o{ skill_versions : versions
    skills ||--o{ skill_executions : runs
    skill_imports ||--o{ skill_approvals : reviewed_in
    scheduler_jobs }o--|| recurring_schedules : spawned_by
    notifications ||--o{ notification_deliveries : sent_via
    conversations ||--o{ voice_sessions : voice_mode
```

## 3. New & Extended Table Definitions (PostgreSQL)

*(Note: `agent_configs` in Base Doc 8 is unified into `agent_versions` to avoid duplicate configuration tables; `daily_reports` is unified with `huddle_reports`.)*

1. **`agent_messages`:** `(id uuid PK, correlation_id uuid, task_id uuid FK tasks, sender_id text, recipient_id text, message_type text, payload jsonb, created_at timestamptz)` — Index `(task_id, created_at)`, `(correlation_id)`.
2. **`agent_handoffs`:** `(id uuid PK, task_id uuid FK tasks, child_task_id uuid FK tasks, from_agent_id text, to_agent_id text, reason text, depth smallint, status text, created_at timestamptz)`.
3. **`dynamic_departments`:** `(id uuid PK, department_key text UNIQUE, proposal_json jsonb, status text CHECK(status IN ('proposed','approved','active','retired')), approval_id uuid FK approvals, created_at timestamptz)`.
4. **`agent_versions`:** *(replaces separate `agent_configs`)* `(id uuid PK, agent_id text FK agents, version text, config_yaml text, system_prompt text, config_sha256 text, status text, is_active bool, created_at timestamptz)` — Unique `(agent_id, version)`.
5. **`skill_imports`:** `(id uuid PK, skill_name text, source_type text, source_uri text, quarantine_path text, scan_report jsonb, scan_passed bool, sha256_digest text, status text, created_at timestamptz)`.
6. **`skill_approvals`:** `(id uuid PK, skill_import_id uuid FK skill_imports, approval_id uuid FK approvals, decided_at timestamptz)`.
7. **`skill_executions`:** `(id uuid PK, skill_id uuid FK skills, skill_version_id uuid FK skill_versions, task_id uuid FK tasks, agent_id text, duration_ms int, success bool, agent_rating smallint, owner_rating smallint, error_text text, executed_at timestamptz)` — Index `(skill_id, executed_at DESC)`.
8. **`recurring_schedules`:** `(id uuid PK, name text UNIQUE, cron_expr text, timezone text DEFAULT 'Asia/Kolkata', department text, task_template jsonb, enabled bool, last_run_at timestamptz, next_run_at timestamptz)`.
9. **`scheduler_jobs`:** `(id uuid PK, schedule_id uuid FK recurring_schedules NULL, task_id uuid FK tasks, dedupe_key text UNIQUE, priority smallint, status text, run_at timestamptz, locked_until timestamptz, retry_count smallint DEFAULT 0)`.
10. **`notification_preferences`:** `(id uuid PK, user_id uuid FK users, notif_type text, channels jsonb, quiet_hours_start time, quiet_hours_end time, min_priority text)` — Unique `(user_id, notif_type)`.
11. **`notifications`:** `(id uuid PK, user_id uuid FK users, notif_type text, priority text, title text, body text, dedupe_key text, occurrence_count int DEFAULT 1, status text DEFAULT 'unread', metadata jsonb, created_at timestamptz, read_at timestamptz)` — Index `(user_id, status, created_at DESC)`.
12. **`notification_deliveries`:** `(id uuid PK, notification_id uuid FK notifications, channel text, status text, attempt_count smallint, last_error text, delivered_at timestamptz)`.
13. **`voice_sessions`:** `(id uuid PK, user_id uuid FK users, conversation_id uuid FK conversations, stt_model text, tts_voice text, detected_languages text[], turn_count int, started_at timestamptz, ended_at timestamptz)` *(no audio blobs stored)*.
14. **`huddle_reports`:** *(replaces `daily_reports`)* `(id uuid PK, report_date date UNIQUE, snapshot_json jsonb NOT NULL, narrative_markdown text, generated_by text, created_at timestamptz)`.
15. **`proactive_events`:** `(id uuid PK, event_type text, source text, fingerprint text, raw_summary text, importance_score smallint, status text, proposed_action jsonb, task_id uuid FK tasks NULL, created_at timestamptz)` — Index `(fingerprint, created_at DESC)`.
16. **`event_subscriptions`:** `(id uuid PK, user_id uuid FK users, event_type text, min_score smallint DEFAULT 50, cooldown_minutes int DEFAULT 720, enabled bool DEFAULT true)`.
17. **`workflow_traces`:** `(id uuid PK, trace_id uuid, span_id uuid UNIQUE, parent_span_id uuid NULL, node_type text, entity_id text, status text, inputs_summary jsonb, outputs_summary jsonb, error_message text, duration_ms int, started_at timestamptz, ended_at timestamptz)` — Index `(trace_id, started_at)`.
18. **`agent_budgets`:** `(id uuid PK, agent_id text UNIQUE FK agents, max_cost_usd_daily numeric(10,4), max_tokens_daily int, max_tool_calls_per_task int, max_external_sends_daily int, current_day_cost numeric(10,4) DEFAULT 0, updated_at timestamptz)`.
19. **`permission_policies`:** `(id uuid PK, subject_type text, subject_id text, resource_action text, effect text CHECK(effect IN ('allow','approval_required','deny')), constraints jsonb, updated_at timestamptz)` — Unique `(subject_type, subject_id, resource_action)`.
20. **`approval_history`:** `(id uuid PK, approval_id uuid FK approvals, previous_status text, new_status text, actor_id uuid, note text, changed_at timestamptz)` *(append-only alongside `audit_log`)*.

## 4. Retention & Migration Rules (80 GB SSD Friendly)
- **Retention Policies (Scheduled Weekly Cleanup Job):**
  - `workflow_traces` & `execution_logs`: **30–90 days**
  - `agent_messages` & `proactive_events`: **90 days**
  - `email_records` / `whatsapp_messages` (metadata + summaries only): **180 days**
  - `audit_log` & `approval_history`: **365+ days** (append-only; `UPDATE`/`DELETE` revoked on app DB role)
- **Migration Strategy:** Forward-only **Alembic** migrations (`alembic revision --autogenerate`), executed before backend startup (`alembic upgrade head`). Every migration includes a tested `downgrade()` for phase rollback.
