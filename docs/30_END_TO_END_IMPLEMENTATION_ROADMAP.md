# 30 — End-to-End Implementation Roadmap (P0–P11)

> **Implementation Status:** **Planned** — Canonical phased plan reconciling Base Doc 15 (`P0–P7`) and Addendum Part 13 (`P0–P11`) for Windows + 8 GB RAM + ~80 GB free SSD + Ollama + n8n.

## Phase Overview & Dependencies

```mermaid
flowchart LR
    P0["P0: Env & Infra"] --> P1["P1: FastAPI + Manager + Chat"]
    P1 --> P2["P2: Agent Registry + Research"]
    P2 --> P3["P3: Skills Registry + Qdrant"]
    P2 --> P4["P4: Scheduler + Agent Comm"]
    P1 --> P5["P5: n8n + Gmail + Approvals"]
    P4 --> P5
    P5 --> P6["P6: WhatsApp + SEO + Keyword"]
    P3 --> P7["P7: Memory + RAG + MCP"]
    P1 --> P8["P8: Voice + Daily Huddle"]
    P5 --> P9["P9: Notifications + Proactive"]
    P3 --> P10["P10: Dynamic Agents"]
    P9 --> P10
    P10 --> P11["P11: Hardening + Cloud Ready"]
```

---

## Detailed Phase Breakdown (P0–P11)

### P0 — Environment & Architecture Validation
- **Sequence:** Verify `.wslconfig` (`memory=3GB`, `processors=4`, `swap=4GB`); install Python 3.12 via `uv`; verify Ollama on host (`ollama pull qwen2.5:3b`, `ollama pull nomic-embed-text`); start Docker Compose (`postgres`, `redis`, `qdrant`, `n8n` with `host.docker.internal:11434`); set up CI (`ruff`, `mypy`, `pytest`).
- **Files:** `docker-compose.yml`, `.env.example`, `backend/pyproject.toml`, `.github/workflows/ci.yml`, `docs/VERSIONS.md`, `docs/DECISIONS.md`.
- **Acceptance Criteria:** `docker compose --profile dev up -d` healthy; `curl http://localhost:11434/api/tags` responds; n8n reachable at `:5678`; `pytest` runs green.
- **Rollback:** `docker compose down -v` & `git reset --hard p0-init`.

### P1 — FastAPI Backend + Manager Agent + Basic Chat
- **Sequence:** SQLAlchemy models + Alembic `0001_core`; Argon2 + JWT auth; Pydantic `TaskEnvelope`/`AgentResult`/`ApprovalRequest`; `ChatOllama` provider adapter + `MAX_CONCURRENT_LOCAL_LLM_CALLS=1` semaphore; LangGraph Manager (`observe→understand→plan→report`) with `langgraph-checkpoint-postgres`; `/auth/login`, `/chat` WS, `/tasks`, `/tasks/{id}/cancel`, `/approvals/{id}/decide`; Next.js `/login`, `/chat`, `/tasks` pages.
- **Dependencies:** `fastapi`, `pydantic`, `langgraph`, `langgraph-checkpoint-postgres`, `langchain-ollama`, `sqlalchemy`, `alembic`, `psycopg[binary,pool]`, `pwdlib[argon2]`, `pyjwt`.
- **Acceptance Criteria:** Owner logs in, chats via WS with Ollama-backed Manager, cancels a running task within `<= 5s`, and approves/rejects a mock action.
- **Rollback:** `alembic downgrade base` + checkout `tag/p0`.

### P2 — Agent Registry + Research Agent
- **Sequence:** `agents` & `agent_versions` migration; `BaseAgent` runtime; `dept_research` (skills + web fetch allowlist + `research_reports` table); Manager `delegate→execute→evaluate→replan` loop; Next.js `/agents`, `/departments` views.
- **Acceptance Criteria:** E2E Research prompt executes via `mgr_central → dept_research`, stores verified sources + dates, no fabricated metrics.
- **Rollback:** `alembic downgrade -1` + `tag/p1`.

### P3 — Skills Registry + Dynamic Skill Discovery
- **Sequence:** `skills`, `skill_versions`, `skill_imports`, `skill_approvals`, `skill_executions` migrations; Qdrant `skills_index` collection (`nomic-embed-text`); static scanner + subprocess sandbox + SHA-256 pinning; seed 23 baseline `SKILL.md` skills; `/skills` UI page.
- **Acceptance Criteria:** Quarantine skill fails static scan on `os.system`; valid skill passes quarantine → approval → Qdrant discovery.
- **Rollback:** Clear `skills_index` Qdrant collection + `alembic downgrade`.

### P4 — Task Scheduler + Agent Communication + Live Tracing
- **Sequence:** `arq` worker + Redis locks + `scheduler_jobs`, `recurring_schedules`, `agent_messages`, `agent_handoffs`, `workflow_traces` migrations; RAM watermark guard; Manager-mediated handoff (`depth <= 3`); WS/SSE trace streaming + Next.js `/executions`, `/monitoring` DAG UI.
- **Acceptance Criteria:** Dependent tasks execute strictly in order; killing worker mid-task resumes cleanly on restart; circular handoff is blocked.
- **Rollback:** Stop `arq` worker + `alembic downgrade`.

### P5 — n8n Integration + Gmail (Email Dept) + Approval Gate
- **Sequence:** FastAPI HMAC outbound client + `/api/v1/events/{type}` inbound receiver (Redis `idempotency_key`); build `WF-SUB-01..09`, `WF-MGR-01..13`, `WF-EML-01..10` inside running n8n UI and export validated JSON to `n8n/workflows/`; `dept_email` + `/email` UI page.
- **Env Vars:** `N8N_WEBHOOK_SECRET`, `GMAIL_OAUTH_*` (inside n8n Credentials).
- **Acceptance Criteria:** Inbound test email triggers `WF-EML-01 → FastAPI → dept_email` draft; **Send** stays blocked until Owner approval with matching `payload_hash`.
- **Rollback:** Deactivate n8n workflows + `tag/p4`.

### P6 — WhatsApp + SEO + Keyword Agents
- **Sequence:** `WF-WA-01..08` (official Cloud API + HTTPS tunnel in dev); `dept_whatsapp` (`/whatsapp`); robots-respecting crawler + `WF-SEO-01..07` + `dept_seo` (`/seo`); `WF-KEY-01..05` + `dept_keyword` (returns `"unavailable"` when provider key missing).
- **Acceptance Criteria:** WhatsApp send blocked without approval; SEO audit detects broken links; Keyword agent never fabricates search volume.
- **Rollback:** Disable `WF-WA-*`, `WF-SEO-*`, `WF-KEY-*` + `tag/p5`.

### P7 — Memory + RAG + MCP Layer + Dev/Business/Reporting Agents
- **Sequence:** Qdrant `knowledge`, `research`, `memory_episodic` collections + chunker + deletion endpoints (`/memory`); `mcp` (`2.3.0`) client + per-agent allowlist + scoped `filesystem`, read-only `github`, and **custom read-only PostgreSQL MCP** (replaces archived server); `dept_dev`, `dept_business`, `dept_reporting`; `/knowledge`, `/memory` UI.
- **Acceptance Criteria:** Cross-department query blocked by MCP allowlist; memory delete removes both PG & Qdrant vectors; custom PG MCP rejects `INSERT`/`COMMIT;`.
- **Rollback:** `tag/p6`.

### P8 — Voice Conversation + Daily AI Huddle
- **Sequence:** `faster-whisper` (`small`/`base` `int8`) + `Piper` (`OHF-Voice/piper1-gpl` + `hi_IN`) WS `/voice/ws` with barge-in & idle unload; `huddle_reports` + `WF-RPT-01..06` + `/voice`, `/huddle` UI.
- **Acceptance Criteria:** Hinglish voice query triggers Huddle synthesis from real DB counts and streams Piper audio; barge-in stops playback `< 500ms`; zero audio files saved.
- **Rollback:** Disable voice router + `tag/p7`.

### P9 — Central Notifications + Proactive Intelligence
- **Sequence:** `notifications`, `notification_deliveries`, `notification_preferences`, `proactive_events`, `event_subscriptions` migrations; two-stage scoring + cooldown deduplication; In-App/Browser/Desktop/Voice dispatch.
- **Acceptance Criteria:** Duplicate broken-link events within cooldown window collapse into 1 notification; urgent event (`score >= 80`) notifies immediately.
- **Rollback:** `tag/p8`.

### P10 — Dynamic Agent Creation System
- **Sequence:** `dynamic_departments` migration; Manager NL department proposal workflow + templates + mock sandbox validator + `activate_agent` approval gate.
- **Acceptance Criteria:** *"Create Social Media Dept"* produces draft YAML + test suite + `ApprovalRequest`, remains inactive until Owner approves.
- **Rollback:** `tag/p9`.

### P11 — Security Hardening + Monitoring + Cloud Readiness
- **Sequence:** `agent_budgets`, `permission_policies`, `approval_history` enforcement; global Emergency Stop; prompt-injection corpus tests, HMAC replay tests, RBAC tests; backup/restore scripts (`pg_dump`, Qdrant snapshots, n8n volume); remaining frontend views (`/security`, `/settings`, `/integrations`, `/workflows`); `local-prod` & `cloud` Compose profiles + Caddy TLS; Playwright E2E suite.
- **Acceptance Criteria:** Full security suite green; backup + restore drill verified; total idle infra RAM fits 8 GB host budget.
- **Rollback:** Previous tagged Docker image + `pg_restore` drill.
