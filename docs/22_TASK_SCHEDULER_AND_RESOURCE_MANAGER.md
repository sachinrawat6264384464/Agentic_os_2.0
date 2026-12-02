# 22 — Centralized Task Scheduler & Resource Manager

> **Implementation Status:** **Planned (Phase P4)** — Lightweight `arq` + PostgreSQL + Redis design tuned specifically for **8 GB RAM** and **~80 GB free SSD**.

## 1. Lightweight Stack Choice (Why No Celery / RabbitMQ)
- **Redis 7 + `arq` (`0.28.0`) + PostgreSQL 16:** Total scheduler + worker overhead stays under **~120 MB RAM** (vs Celery + RabbitMQ ~500+ MB).
- **`scheduler_jobs` & `recurring_schedules`** live in PostgreSQL for durability across restarts; active execution queues & distributed locks live in Redis.

## 2. Supported Task Classes

| Class | Trigger Mechanism | Queue Lane | Priority Weight |
|---|---|---|---|
| Immediate / Owner-triggered | FastAPI `/api/v1/chat` or `/tasks` | `q:urgent` / `q:high` | `100` / `75` |
| Event-triggered (n8n) | `POST /api/v1/events/{type}` | `q:high` / `q:normal` | `75` / `50` |
| Dependent tasks | Unlocked when `task_dependencies` satisfied | Inherited from parent | `50` |
| Parallel subtasks | LangGraph fan-out via `arq` | `q:normal` | `50` |
| Scheduled / Delayed | `arq` `defer_until` + PG `scheduler_jobs` | `q:normal` | `40` |
| Recurring tasks | `recurring_schedules` cron tick (every 30s) | `q:low` | `25` |
| Background (indexing/cleanup) | Idle window (`active_foreground == 0`) | `q:background` | `10` |

## 3. Resource-Aware Scheduling for 8 GB RAM + Ollama

```mermaid
flowchart TD
    J["Pending Job in PostgreSQL"] --> D{"Dependencies Met?"}
    D -- No --> W["Keep status=queued"]
    D -- Yes --> M{"Host RAM Free >= 1.2 GB?"}
    M -- No --> B["Defer 15s (Backpressure)"]
    M -- Yes --> L{"Needs Local Ollama?"}
    L -- Yes --> S["Acquire Redis Semaphore: llm:local (cap=1)"]
    L -- No --> IO["Acquire Semaphore: io:tools (cap=4)"]
    S --> X["Acquire Task Lock lock:task:{id} & Execute"]
    IO --> X
```

### Resource & Concurrency Guardrails
1. **Local Ollama Serialization:** `MAX_CONCURRENT_LOCAL_LLM_CALLS = 1` enforced via Redis semaphore (`llm:local:slot`). Prevents two agents loading models or thrashing swap on 8 GB RAM.
2. **Voice Mutual Exclusion:** When a WebSocket voice session (`faster-whisper` + `Piper`) is active, background non-urgent jobs (`q:background`, `q:low`) are paused automatically.
3. **RAM Watermark Monitor:** Worker checks `psutil.virtual_memory().available` before dequeuing heavy jobs; if `< 900 MB` free, background tasks defer and an alert is logged.
4. **Disk Budget (~80 GB free SSD):** Log retention (90d), Qdrant quantized payloads, `docker system` log rotation (`max-size: 10m`, `max-file: 3`), and zero raw voice/email body storage.

## 4. Locking, Deduplication, Timeouts, Retries & Recovery
- **Task Locking:** `SET lock:task:{task_id} {worker_id} NX EX 300` with heartbeat renewal every 30s.
- **Duplicate Prevention:** `dedupe_key` (`sha256(agent_id + normalized_goal + time_bucket)`) checked in Redis (`SETNX idem:sched:{key} EX 600`) and `scheduler_jobs.dedupe_key`.
- **Agent Availability & Workload:** `agents.status == 'active'` and `active_tasks_count < max_concurrent_tasks` (default `1` for LLM-heavy, `2` for I/O).
- **Timeouts & Retries:** Default task timeout `180s` (`600s` for research/SEO crawls). Exponential backoff (`15s, 60s, 180s`), max 3 retries before marking `failed`.
- **Cancellation:** `POST /api/v1/tasks/{id}/cancel` sets `cancel_requested=true` in PG + `SET cancel:{task_id} 1 EX 3600` in Redis; every LangGraph node and `arq` step checks this flag (`<= 5s` stop SLA).
- **Crash / Restart Recovery:** On FastAPI/worker startup, a recovery sweeper scans `tasks WHERE status='running'` whose Redis lock (`lock:task:{id}`) expired, marks the stale attempt interrupted, and resumes from the last `langgraph-checkpoint-postgres` checkpoint (or marks `failed` if `retry_count >= max_retries`).
