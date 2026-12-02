# Architecture Decisions Log (`docs/DECISIONS.md`)

## ADR-001: Local Host PostgreSQL as Primary Database (vs Docker Postgres)
- **Context:** Host has 8 GB RAM and Windows-installed PostgreSQL. Running Postgres inside Docker/WSL2 duplicates daemon memory and eats into the 2.5–3 GB WSL2 cap.
- **Decision:** Use the Owner's **local host PostgreSQL** (`localhost:5432`, database `awf`) as the primary relational store + LangGraph checkpointer (`langgraph-checkpoint-postgres`). Docker Compose runs `redis`, `qdrant`, and `n8n` (connecting to host Postgres and host Ollama via `host.docker.internal`). An optional `docker-postgres` Compose profile is included as a fallback if needed.
- **Consequences:** Saves ~200–350 MB WSL2 RAM; requires creating `awf` database & user locally (and ensuring PostgreSQL listens on `127.0.0.1` + Docker bridge if n8n accesses it directly).

## ADR-002: Ollama Local-First LLM with Strict Concurrency Cap (`cap=1`)
- **Context:** User wants Ollama + n8n on 8 GB RAM.
- **Decision:** Default to `qwen2.5:3b` (chat/routing) + `nomic-embed-text` (embeddings) via host Ollama (`http://localhost:11434`), serialized by Redis semaphore `MAX_CONCURRENT_LOCAL_LLM_CALLS=1`, with `OLLAMA_KEEP_ALIVE=2m` and optional cloud fallback (`LLM_FALLBACK_PROVIDER=none` by default).

## ADR-003: Replace Archived `@modelcontextprotocol/server-postgres`
- **Context:** Official reference MCP Postgres server was archived due to multi-statement SQL injection bypasses.
- **Decision:** Implement a custom read-only Python MCP server in P7 using `mcp==2.3.0` + `psycopg` bound to a dedicated `awf_ro` read-only role.

## ADR-004: Python 3.12 Virtual Environment via `uv`
- **Context:** Host has Python `3.14.6`, where C-extension wheels (`faster-whisper`, `ctranslate2`, `psycopg`) lag behind.
- **Decision:** Pin `requires-python = ">=3.12,<3.14"` in `backend/pyproject.toml` and manage `.venv` with Python `3.12`.
