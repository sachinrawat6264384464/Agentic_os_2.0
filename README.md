# Agentic_os_2.0 — Personal AI Workforce Operating System

A **local-first, privacy-first multi-agent AI operating system** for a single Owner/CEO, architected to run on an **8 GB RAM Windows machine** using **Host Ollama**, **Local PostgreSQL 13**, **n8n**, **Redis**, **Qdrant**, **FastAPI**, and a **21-route Next.js (TypeScript) Dashboard**.

---

## System Architecture

```mermaid
flowchart LR
    Owner["Owner (Next.js 21-Route UI / Voice)"] <-->|HTTP / WebSocket / SSE| API["FastAPI Monolith (Host)"]
    API --> Mgr["Central Manager (mgr_central: 10-Node Guarded Loop)"]
    Mgr -->|TaskEnvelope & Scheduler| Depts["8 Dept Agents + Dynamic Agents"]
    Mgr <-->|Concurrency Cap = 1| Ollama["Host Ollama (qwen2.5:3b + nomic-embed-text)"]
    Depts <-->|Procedures & Tools| SkillsMCP["23-Skill Registry + Scoped MCP"]
    API <-->|HMAC-SHA256 + Idempotency| n8n["Self-Hosted n8n (Docker)"]
    n8n -->|host.docker.internal:11434| Ollama
    Mgr <-->|State, Checkpoints & Audit| PG["Local PostgreSQL 13 (Host)"]
    API <-->|Queues, Locks, Dedupe| Redis["Redis 7 (Docker)"]
    Depts <-->|RAG & Skill Discovery| Qdrant["Qdrant v1.20.0 (Docker)"]
```

---

## Core Capabilities (Phases P0–P11 Built)

### 1. 9 Core Agents + Approval-Gated Dynamic Agents
- **Central Manager (`mgr_central`):** 10-node guarded state machine (`observe → understand → plan → select_skills → delegate → execute → monitor → evaluate → replan → report`) with PostgreSQL checkpoints, `max_iterations=12`, `max_replans=3`, repeated-action loop detection, handoff cycle/depth guards (`<= 3`), and task cancellation.
- **8 Specialized Departments:**
  1. `dept_research` — Source-cited research reports
  2. `dept_seo` — `robots.txt`-respecting HTML, metadata, broken-link, and JSON-LD GEO/AEO audits
  3. `dept_keyword` — Keyword intent & clustering (strict anti-fabrication: returns `"unavailable"` without a configured provider)
  4. `dept_email` — Gmail triage & reply drafting (**send blocked until Owner approval**)
  5. `dept_whatsapp` — WhatsApp Cloud API triage & drafting (**send blocked until Owner approval**)
  6. `dept_dev` — Read-only code review & debugging (merge/deploy prohibited)
  7. `dept_business` — Market analysis & approval-gated proposals
  8. `dept_reporting` — Grounded metrics aggregation & **Daily AI Huddle** strictly from real DB records
- **Dynamic Department Creation:** Propose new departments in natural language; generates validated `AgentSpec` + tests and remains inactive until explicit Owner approval.

### 2. Skills Ecosystem & Scoped MCP
- **23 Baseline `SKILL.md` Skills** materialized under `skills/enabled/` with `metadata.yaml`.
- **11-Stage Quarantine Pipeline:** Imported skills enter `skills/_quarantine/`, undergo AST & regex static scanning (blocking `subprocess`, `socket`, `eval`, `exec`, `os.environ`, prompt-injection phrases), require Owner approval, and are **SHA-256 pinned** (auto-disabled on tamper).
- **Scoped MCP Layer:** Per-agent tool allowlists, `./workspace` path-jail enforcement, and a custom single-statement `SELECT`-only PostgreSQL MCP adapter (replacing the archived `@modelcontextprotocol/server-postgres`).

### 3. Automation, Voice, Notifications & Security
- **n8n Integration:** Outbound/inbound HMAC-SHA256 webhook verification with 300s replay window and `idempotency_key` deduplication, plus `host.docker.internal:11434` bridge to Host Ollama.
- **Zero-Trust Approvals & Governance:** Argon2id + JWT RBAC (`AWF_` prefixed config to prevent env collisions), `<untrusted_data>` prompt-injection delimiters, cryptographic `payload_hash` TOCTOU verification on all external sends/activations, Fernet secret encryption, immutable `audit_log`, and a global **Emergency Stop** kill switch.
- **Proactive Intelligence & Notifications:** Two-stage scoring with cooldown deduplication, quiet-hours awareness, and grounded **Daily AI Huddle** generation.
- **Voice & 21-Route Frontend:** Push-to-talk / WebSocket voice pipeline with barge-in and zero audio retention, plus a dark-mode Next.js App Router command center (`/dashboard`, `/chat`, `/voice`, `/huddle`, `/tasks`, `/agents`, `/departments`, `/skills`, `/workflows`, `/executions`, `/monitoring`, `/email`, `/whatsapp`, `/research`, `/seo`, `/knowledge`, `/memory`, `/integrations`, `/security`, `/settings`, `/login`).

---

## Repository Structure

```text
├── backend/                  # FastAPI monolith, agents, manager, skills, MCP, scheduler, Alembic, tests
├── frontend/                 # Next.js (App Router, TypeScript, Tailwind) 21-route UI
├── docs/                     # Complete technical specs (VERSIONS.md, DECISIONS.md, 00_, 18_–31_)
├── infra/                    # Local PostgreSQL 13 setup, backup/restore scripts, Caddyfile, .wslconfig
├── n8n/                      # n8n workflow export directory & integration docs
├── skills/                   # _quarantine/, custom/, enabled/ (23 baseline SKILL.md modules)
├── workspace/                # Scoped filesystem sandbox for MCP file tools
├── docker-compose.yml        # Profiles: dev (Redis, Qdrant, n8n), docker-postgres, local-prod, cloud
└── .env.example              # AWF_* environment template
```

---

## Windows (8 GB RAM) Quickstart

1. **Configure Environment & Local PostgreSQL 13:**
   ```powershell
   copy .env.example .env
   # Edit .env with strong secrets and your local Postgres password
   powershell -ExecutionPolicy Bypass -File infra/scripts/setup_local_postgres.ps1
   ```
   *(Recommended: copy `infra/wslconfig.example` to `%UserProfile%\.wslconfig` and run `wsl --shutdown` to cap Docker WSL2 RAM at 3 GB.)*

2. **Start Docker Services & Pull Ollama Models:**
   ```powershell
   docker compose --profile dev up -d
   ollama pull qwen2.5:3b
   ollama pull nomic-embed-text
   ```

3. **Run Backend (Host):**
   ```powershell
   cd backend
   python -m alembic upgrade head
   python -m uvicorn app.main:app --reload --port 18000
   ```

4. **Run Frontend (Host, New Terminal):**
   ```powershell
   cd frontend
   npm install
   npm run typecheck
   npm run dev
   ```

5. **Open:** Frontend `http://localhost:3000` · Backend Docs `http://localhost:18000/docs` · n8n `http://localhost:15678`

---

## Verification & Testing Scope

```powershell
cd backend
python -m pytest tests/test_config.py tests/test_security_and_auth.py tests/test_manager_and_agents.py tests/test_skills_mcp_scheduler.py tests/test_huddle_proactive_dynamic_governance.py tests/test_e2e_tasks_and_api.py -p no:langsmith -v
```
- **Observed Result:** `18 passed in 11.65s` (covers auth/JWT/Argon2, HMAC replay, `<untrusted_data>`, `payload_hash` TOCTOU, 9-agent/23-skill seeding, offline Ollama resilience, quarantine AST/SHA-256 tamper detection, MCP path-jail & SQL injection guards, scheduler DAG/crash recovery, Daily Huddle, proactive cooldowns, dynamic department approval gate, emergency stop, and frontend-to-backend route/link parity).
- **Host Validation Required:** Tests ran against SQLite in-memory DB with fake/offline LLM clients; run `tests/test_health.py`, `alembic upgrade head` against live PostgreSQL 13, live `Ollama`, `docker compose --profile dev up -d`, and `frontend` `npm run typecheck` directly on your host.

---

## Technical Documentation
Full architecture blueprints live in [`docs/`](docs/):
- [`docs/VERSIONS.md`](docs/VERSIONS.md) & [`docs/DECISIONS.md`](docs/DECISIONS.md)
- [`docs/00_MASTER_ARCHITECTURE_BASE.md`](docs/00_MASTER_ARCHITECTURE_BASE.md)
- [`docs/18_AGENT_COMMUNICATION_ARCHITECTURE.md`](docs/18_AGENT_COMMUNICATION_ARCHITECTURE.md) through [`docs/31_MISSING_FEATURES_AND_ARCHITECTURE_GAP_ANALYSIS.md`](docs/31_MISSING_FEATURES_AND_ARCHITECTURE_GAP_ANALYSIS.md)
