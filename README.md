# Agentic_os_2.0 — Personal AI Workforce

Local-first, privacy-first multi-agent AI operating system for a single Owner/CEO, featuring:
- **9 Core Agents:** 1 Central Manager (`mgr_central` via LangGraph) + 8 specialized Department Agents (`Research`, `SEO`, `Keyword`, `Email`, `WhatsApp`, `Development`, `Business`, `Reporting`), plus approval-gated dynamic department creation.
- **Local LLM Engine:** Host **Ollama** (`qwen2.5:3b` + `nomic-embed-text`) tuned for an **8 GB RAM** Windows machine (`MAX_CONCURRENT_LOCAL_LLM_CALLS=1`) with optional cloud fallback.
- **Automation Backbone:** Self-hosted **n8n** connected to FastAPI (HMAC + idempotency) and Host Ollama (`http://host.docker.internal:11434`).
- **Storage Split:** Local **PostgreSQL** (durable operational state, approvals, audit logs, LangGraph checkpointer), Docker **Redis** (`arq` queues, locks, idempotency, WS pub/sub), Docker **Qdrant** (semantic memory & skill discovery).

## Architecture Documentation
See [`docs/`](docs/) for the full technical specifications (`VERSIONS.md`, `00_MASTER_ARCHITECTURE_BASE.md`, and `18_` through `31_`).

## Quickstart (Phase P0)
1. Copy `.env.example` to `.env` and update secrets & local PostgreSQL credentials.
2. Cap WSL2 memory in `%UserProfile%\.wslconfig` (`memory=3GB`, `processors=4`, `swap=4GB`) and run `wsl --shutdown`.
3. Start infrastructure services:
   ```powershell
   docker compose --profile dev up -d
   ```
4. Pull Ollama models on host:
   ```powershell
   ollama pull qwen2.5:3b
   ollama pull nomic-embed-text
   ```
