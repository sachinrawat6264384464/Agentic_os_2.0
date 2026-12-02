# Verified Versions & Compatibility Matrix (`docs/VERSIONS.md`)

> Verified via official documentation / package registries on **2026-12-02** for **Personal AI Workforce** (`d:\agents_os_2.0`).
> Host machine checked: Windows, Python `3.14.6` (system), Node `v24.18.0`, Docker `29.10.1`, Git `2.47.1.windows.1`, Ollama CLI `0.40.19`.

## 1. Python Runtime & Backend Stack

> [!IMPORTANT]
> Host Python is `3.14.6`, while the target runtime is **Python `3.12.x`** (via `uv python install 3.12` inside `.venv`) because C-extension wheels (`faster-whisper` / `ctranslate2`, `onnxruntime`, `psycopg`, `piper`) are best supported on 3.12 without local C++ compilation issues.

| Component | Verified Version / Pin | Notes |
|---|---|---|
| Python (venv target) | `3.12` (recommended) | `fastapi` requires `>= 3.11`; use `uv` to manage 3.12 venv |
| `fastapi` | `0.165.0` | API + WebSocket gateway |
| `pydantic` | `2.14.3` | v2 contracts (`TaskEnvelope`, `AgentMessage`, etc.) |
| `langgraph` | `1.2.24` | Manager & agent state graphs |
| `langgraph-checkpoint-postgres` | `3.2.1` | Persistent graph checkpointing in PostgreSQL |
| `langchain-ollama` | `1.2.0` | `ChatOllama` / `OllamaEmbeddings` adapter |
| `sqlalchemy` | `2.1.9` (or `2.0.58` LTS) | Async ORM with `psycopg` |
| `alembic` | `1.20.1` | Schema migrations |
| `psycopg` (`psycopg[binary,pool]`) | `3.3.9` | PostgreSQL 3 driver |
| `redis` (`redis-py`) | `8.2.0` | Queues, locks, idempotency, pub/sub |
| `arq` | `0.28.0` | Lightweight async Redis worker (replaces Celery) |
| `qdrant-client` | `1.20.0` | Vector store client |
| `mcp` | `2.3.0` | Official Model Context Protocol Python SDK |
| `faster-whisper` | `1.2.1` | Local STT via CTranslate2 (`small` / `base` `int8`) |
| `piper` TTS | `OHF-Voice/piper1-gpl` | `rhasspy/piper` is archived; voices at `rhasspy/piper-voices` (`hi_IN`) |

## 2. Frontend Stack

| Component | Verified Version / Pin | Notes |
|---|---|---|
| Node.js | `v24.18.0` (installed) / `20–22 LTS` | Compatible with Next.js 15/16 |
| `next` | `16.4.6` (or `15.x` LTS) | App Router + TypeScript |

## 3. Infrastructure Containers (`docker-compose.yml`)

| Service | Image / Tag | Notes |
|---|---|---|
| PostgreSQL (Primary — Local Host) | **Local PostgreSQL `13.x`** (`C:\Program Files\PostgreSQL\13\bin\psql.exe`) | Installed natively on Windows host (`localhost:5432`, DB `awf`); saves ~200–350 MB WSL2 RAM. Optional Docker fallback `postgres:16-alpine` under profile `docker-postgres`. |
| Redis | `redis:7.4-alpine` | Task queue (`arq`), locks, idempotency, WS pub/sub |
| Qdrant | `qdrant/qdrant:v1.20.0` | Vector collections (`knowledge`, `research`, `memory_episodic`, `skills_index`) |
| n8n | `docker.n8n.io/n8nio/n8n:stable` (pin exact `2.x`/`3.x` tag after pull) | Community Edition self-hosted; `extra_hosts: host.docker.internal:host-gateway` for Ollama & local Postgres |
| Ollama (Host) | Client `0.40.19` (installed on Windows host) | Runs natively on host at `http://localhost:11434`; containers reach via `http://host.docker.internal:11434` |

## 4. Verified External / Integration Caveats

1. **PostgreSQL MCP Server (`@modelcontextprotocol/server-postgres`):** **ARCHIVED / DEPRECATED** in `modelcontextprotocol/servers-archived` due to multi-statement SQL injection bypasses. **Do NOT use it.** Build a thin, custom read-only Python MCP server using `mcp==2.3.0` + `psycopg` with a dedicated PostgreSQL read-only role, `default_transaction_read_only = on`, and single-statement AST/regex validation.
2. **n8n Node Identifiers (Verified):**
   - `n8n-nodes-base.webhook` (`responseMode: "responseNode"` when paired with `respondToWebhook`)
   - `n8n-nodes-base.respondToWebhook`
   - `n8n-nodes-base.scheduleTrigger`
   - `n8n-nodes-base.httpRequest`
   - `n8n-nodes-base.code`
   - `n8n-nodes-base.if`
   - `n8n-nodes-base.switch`
   - `n8n-nodes-base.merge`
   - `n8n-nodes-base.splitInBatches` (UI: Loop Over Items)
   - `n8n-nodes-base.executeWorkflow`
   - `n8n-nodes-base.wait`
   - `n8n-nodes-base.errorTrigger` (separate execution context — cannot directly reply to original caller's `respondToWebhook`)
   - `n8n-nodes-base.gmail`
   - `n8n-nodes-base.postgres`
   - `@n8n/n8n-nodes-langchain.lmChatOllama` (UI: Ollama Chat Model)
3. **n8n CLI Workflow Import (Verified):**
   - `docker exec -u node -it <container> n8n import:workflow --input=/tmp/workflow.json` (or `--separate` for directories).
   - Export actual JSON only from the running pinned n8n instance so `typeVersion` matches.
4. **Ollama Native API Endpoints (Verified):**
   - Chat + Tools + JSON Schema Structured Outputs: `POST /api/chat` (`tools` and `format` should generally be used independently, as combining `format` schema with `tools` can conflict on some models).
   - Embeddings: `POST /api/embed` (batch string list supported via `"input": [...]`).
5. **Piper TTS Repository & Hindi Voices (Verified):**
   - Active code repo: `OHF-Voice/piper1-gpl` (GPL-3.0-or-later).
   - Voice checkpoints: `rhasspy/piper-voices` on Hugging Face includes `hi_IN` (e.g., `hi_IN-rohan-medium`).
