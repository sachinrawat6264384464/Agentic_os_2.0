# 31 — Missing Features & Architecture Gap Analysis

> **Scope:** Cross-review of Base Docs 1–17 + Master Addendum (Docs 18–30) + Local Ollama + n8n + 8 GB RAM / ~80 GB free SSD constraints.

## 1. Overlaps & Inconsistencies Identified and Resolved

| # | Conflict / Overlap Found | Where | Resolution Applied |
|---|---|---|---|
| 1 | **Cloud-only LLM vs Local Ollama** | Base Doc 0.2 & Doc 17 forbade local LLMs on 8 GB RAM; User requires Ollama | Reconciled in `00_MASTER_ARCHITECTURE_BASE.md` & Doc 22: Ollama (`1.5B–3B/4B` Q4 + `nomic-embed-text`) is default with `MAX_CONCURRENT_LOCAL_LLM_CALLS=1`, `OLLAMA_KEEP_ALIVE=2m`, voice/LLM mutual exclusion, and optional cloud fallback |
| 2 | **Archived MCP Postgres Server** | Base Doc 7 suggested evaluating official `@modelcontextprotocol/server-postgres` | Verified archived/deprecated due to SQL multi-statement bypass. Replaced in `VERSIONS.md` & P7 with a custom thin read-only Python MCP server (`mcp==2.3.0` + read-only PG role) |
| 3 | **Archived Piper TTS Repo** | Base Doc 0.4 pointed to `rhasspy/piper` | Verified moved to `OHF-Voice/piper1-gpl` (voices at `rhasspy/piper-voices` including `hi_IN`) |
| 4 | **Host Python `3.14.6` vs Target `3.12`** | Local machine check vs Base Doc 3 | Pinned `.venv` to Python `3.12` via `uv` so `faster-whisper` / `ctranslate2` / `psycopg` wheels install cleanly |
| 5 | **Roadmap P0–P7 vs P0–P11** | Base Doc 15 vs Addendum Part 13 | Adopted granular `P0–P11` in Doc 30 while preserving every Doc 15 acceptance gate |
| 6 | **Duplicate Table Naming** | Base Doc 8 (`agent_configs`, `daily_reports`) vs Addendum Part 12 (`agent_versions`, `huddle_reports`) | Unified in Doc 29: `agent_versions` replaces `agent_configs`; `huddle_reports` replaces `daily_reports` |
| 7 | **n8n Error Trigger vs Sync Webhook** | Base Doc 6 & Addendum Part 4 | Documented in Doc 21: `n8n-nodes-base.errorTrigger` runs in a separate context and cannot reply via `respondToWebhook`; must invoke `WF-SUB-04` async error callback |
| 8 | **n8n ↔ Host Ollama Networking** | Missing in Base Doc 6 | Added `extra_hosts: host.docker.internal:host-gateway` & `http://host.docker.internal:11434` credential wiring |

## 2. Capabilities Status Matrix
- **Currently Implemented in Code (`d:\agents_os_2.0`):** **None** (workspace only contains `docs/` architecture specifications created in this session).
- **Fully Specified & Ready for P0–P11 Build:** All 9 core agents, Manager LangGraph loop, dynamic agent creation, 11-stage skills lifecycle, n8n workflows + subworkflows, Redis/`arq` scheduler, proactive intelligence, voice, central notifications, trace visualization, governance/kill-switch, daily huddle, unified DB schema.
- **External Prerequisites (User Setup Required in Later Phases):**
  - P0: Ollama model pulls (`qwen2.5:3b`, `nomic-embed-text`) & `.wslconfig` memory cap
  - P5: Google Cloud Gmail OAuth credentials
  - P6: Meta Developer WhatsApp Cloud API app + public HTTPS tunnel (Cloudflare Tunnel/ngrok) + optional Keyword provider API key

## 3. Final Architecture Gap Checklist

| Requirement Area | Status | Notes / Validation Needed |
|---|---|---|
| Agent Communication & Pydantic Contracts (`18_`) | **Fully Documented** | Validate JSON schema outputs with chosen 3B Ollama model in P1 |
| Dynamic Agent Creation & Governance (`19_`) | **Fully Documented** | Requires P10 sandbox mock-runner validation |
| Agentic Skills Ecosystem & Quarantine (`20_`) | **Fully Documented** | Static AST scanner rules tested in P3 |
| n8n Automation Blueprint & Ollama Bridge (`21_`) | **Fully Documented** | Export & validate real `.json` against running n8n container in P5–P6 |
| Centralized Task Scheduler & 8 GB RAM Manager (`22_`) | **Fully Documented** | Benchmark real Windows+WSL2 RAM footprint during P0/P4 |
| Proactive Intelligence Pipeline (`23_`) | **Fully Documented** | Tune cooldown/scoring weights with real events in P9 |
| Voice Conversation Architecture (`24_`) | **Fully Documented** | Benchmark `faster-whisper` Hinglish WER & `hi_IN` Piper voice in P8 |
| Central Notification System (`25_`) | **Fully Documented** | Desktop toast adapter optional on Windows |
| Workflow Visualization & Live Tracing (`26_`) | **Fully Documented** | Verify WS/SSE reconnect replay in P4 |
| Governance, Approvals & Kill Switch (`27_`) | **Fully Documented** | Test `payload_hash` TOCTOU rejection in P5/P11 |
| Daily AI Huddle & Grounded Metrics (`28_`) | **Fully Documented** | Verify zero-fabrication assertions in P8 |
| Complete DB & Event Architecture (`29_`) | **Fully Documented** | Run Alembic migration + downgrade tests across P1–P10 |
| End-to-End Implementation Roadmap (`30_`) | **Fully Documented** | P0–P11 phased execution ready to begin |
| Live Runtime Code & Tests | **Pending Implementation** | Begins at Phase P0 once Owner approves start |
