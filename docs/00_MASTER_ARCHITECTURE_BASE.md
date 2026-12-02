# Master Architecture Baseline & Reconciliation (`docs/00_MASTER_ARCHITECTURE_BASE.md`)

This document consolidates the **17 Base Architecture Specifications (Docs 1–17)** with the **Master Addendum (Docs 18–31)** and the **Ollama + n8n + 8 GB RAM** operational constraints so every subsequent specification (`18_`–`31_`) shares one consistent, non-contradictory architecture.

## 1. Core Responsibility Split (Preserved)

| Layer | Responsibility | When Used | When NOT Used |
|---|---|---|---|
| **Python + LangGraph** | Reasoning, planning, Manager loop, state machine, agent runtime | Multi-step decisions, evaluation, replanning | Simple fixed webhook/API triggers |
| **n8n (Self-Hosted)** | Triggers (Gmail, WhatsApp, Cron), schedules, retries, notifications, app glue | Event-driven & deterministic pipelines | Complex autonomous planning |
| **MCP (`mcp` SDK)** | Standardized least-privilege external tool interface | Reusable tools across agents (scoped FS, read-only GitHub, custom read-only PG) | Internal one-off Python logic |
| **Skills (`SKILL.md`)** | Reusable procedural knowledge + optional sandboxed scripts | Repeatable domain SOPs (SEO audit, email triage) | Live data transport |
| **PostgreSQL 16/17** | Source of truth: tasks, agents, skills, approvals, audit logs, checkpointer | All durable operational records | Ephemeral locks or vectors |
| **Redis 7** | `arq` job queues, distributed locks, idempotency keys (24h), WS pub/sub | High-churn coordination & real-time events | Long-term audit storage |
| **Qdrant** | Semantic vector search (`knowledge`, `research`, `memory_episodic`, `skills_index`) | RAG & semantic skill discovery | Relational transactions |
| **Ollama (Host)** | Local LLM inference (`/api/chat`) + local embeddings (`/api/embed`) | Default local-first LLM & embedding provider | Large 70B models on 8 GB RAM |

## 2. The 9 Core Agents (1 Manager + 8 Department Agents)

1. **Central Manager Agent** (`mgr_central`) — LangGraph state machine (`observe → understand → plan → select_skills → delegate → execute → monitor → evaluate → replan → report`).
2. **Research Agent** (`dept_research`) — Web research, source verification, trend analysis, fact-checking.
3. **SEO Agent** (`dept_seo`) — Robots-respecting crawler, technical/on-page/schema/GEO-AEO audits.
4. **Keyword Research Agent** (`dept_keyword`) — Discovery, clustering, intent classification, content gap (strict rule: missing provider data = `"unavailable"`, never fabricated).
5. **Email Agent** (`dept_email`) — Gmail metadata/summary classification, reply drafting (Send = Owner approval).
6. **WhatsApp Agent** (`dept_whatsapp`) — Cloud API webhook processing, classification, drafting (Send = Owner approval).
7. **Development Agent** (`dept_dev`) — Code review, debugging, read-only GitHub intelligence, test/doc analysis (merge/deploy forbidden).
8. **Business Intelligence Agent** (`dept_business`) — Market research, lead discovery, proposal drafting (outbound = Owner approval).
9. **Reporting Agent** (`dept_reporting`) — Daily AI Huddle, metrics synthesis strictly from DB execution records.

*(Plus dynamically proposed departments/agents created via Part 2 / Doc 19, gated by Owner approval.)*

## 3. Critical Architectural Reconciliations (Base 17 vs Addendum vs Ollama)

### 3.1 Ollama vs 8 GB RAM Hardware Budget (Reconciliation #1)
- **Base Doc 0.2 / Doc 17** stated: *"8GB RAM -> No large local LLMs; use cloud LLM API."*
- **User + Addendum Requirement**: Use **Ollama** locally alongside **n8n** on an **8 GB RAM / ~80 GB free SSD** Windows laptop with Docker Desktop + WSL2.
- **Reconciled Design**:
  1. **Memory Budget Partitioning (8 GB Total Host RAM):**
     - Windows OS + browser UI: ~2.5 GB
     - WSL2 / Docker (`postgres`, `redis`, `qdrant`, `n8n` capped via `.wslconfig` `memory=2560MB` or `3GB` + swap): ~2.0–2.5 GB
     - FastAPI + `arq` worker (dev on host, outside Docker): ~300–500 MB
     - **Ollama (on Windows host, loaded on-demand with `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_KEEP_ALIVE=2m`)**: ~2.0–2.8 GB
  2. **Model Sizing Rules for 8 GB RAM:**
     - **Primary Chat / Routing / Light Agents:** Quantized **1.5B–3B/4B** models (e.g., `qwen2.5:3b` or `llama3.2:3b` or `qwen3:1.7b` / `qwen3:4b` Q4_K_M, ~1.5–2.6 GB RAM).
     - **Embeddings:** Lightweight local embedder (`nomic-embed-text` ~274 MB or `all-minilm` ~45 MB; avoid keeping `bge-m3` loaded simultaneously with a chat model).
     - **Strict Concurrency Cap:** `MAX_CONCURRENT_LOCAL_LLM_CALLS=1` (serialize local Ollama inference via `arq`/asyncio semaphore so two agents never trigger OOM swapping).
     - **Optional Hybrid Fallback:** Provider abstraction (`LLM_PROVIDER=ollama` default, `LLM_FALLBACK_PROVIDER=anthropic|openai|gemini|none`) allows routing complex Manager multi-tool planning to a cloud API *only* if enabled by the Owner.
  3. **Voice + Ollama Mutual Exclusion on 8 GB RAM:**
     - `faster-whisper` (`base`/`small` `int8`) + `Piper` load lazily and unload idle models (`STT_IDLE_UNLOAD_S=120`) so Voice STT and Ollama 3B/4B don't exhaust physical RAM simultaneously.

### 3.2 Roadmap Reconciliation: P0–P7 (Doc 15) vs P0–P11 (Part 13)
- Doc 15 defined 8 phases (`P0–P7`); Addendum Part 13 expanded this into 12 granular phases (`P0–P11`).
- **Adopted Canonical Roadmap:** **P0–P11** (documented in `30_END_TO_END_IMPLEMENTATION_ROADMAP.md`), preserving every deliverable and gate from P0–P7 without dropping any feature.

### 3.3 Security & Data Rules (Preserved Everywhere)
- All external content (emails, WhatsApp, web pages, scraped HTML, imported `SKILL.md` instructions, MCP tool output) is wrapped in `<untrusted_data>` tags; LLMs never gain permission escalation from data.
- Every external side effect (sending email/WhatsApp, deleting data, activating a dynamic agent, installing an external skill, adding an MCP server, production deploys) requires **Owner Approval** verified by cryptographic **`payload_hash` (SHA-256)** + expiry window.
- Never fabricate metrics, execution counts, keyword volumes, or rankings. Missing data = `"unavailable"`.
- No audio recordings stored by default; raw email/WhatsApp bodies not persisted by default (metadata + summary + encrypted/on-demand fetch).
