# 25 — Central Notification System

> **Implementation Status:** **Planned (Phase P9)** — Replaces ad-hoc alerts with one unified, deduplicated notification bus.

## 1. Notification Pipeline & Channels

```mermaid
flowchart LR
    S["Producers: Manager / n8n / Scheduler / Security"] --> API["NotificationService (FastAPI)"]
    API --> DEDUPE{"Redis Dedupe Key Exists?"}
    DEDUPE -- Yes --> SKIP["Suppress & Increment Hit Count"]
    DEDUPE -- No --> PG["Persist notifications Row"]
    PG --> PREF["Check notification_preferences & Quiet Hours"]
    PREF --> C1["In-App (WS / SSE)"]
    PREF --> C2["Browser Web Push / Notification API"]
    PREF --> C3["Windows Desktop Toast (optional local helper)"]
    PREF --> C4["Voice Announcement (if voice session active)"]
    PREF --> C5["Email Digest (optional Gmail/SMTP)"]
```

## 2. Notification Types & Priority Matrix

| Type | Default Priority | Quiet Hours Override? | Default Channels |
|---|---|---|---|
| `security_alert` | `critical` | **Yes** | In-App, Browser, Desktop, Email |
| `approval_required` | `high` | **Yes** (if `urgent`) | In-App, Browser, Desktop, Voice |
| `important_whatsapp` | `high` | Configurable | In-App, Browser, Voice |
| `important_email` | `high` | Configurable | In-App, Browser |
| `agent_error` | `high` | No | In-App, Browser |
| `task_failed` | `normal` | No | In-App |
| `deadline_reminder` | `high` | No | In-App, Browser, Desktop |
| `daily_huddle` | `normal` | Delivered at scheduled time | In-App, Voice |
| `proactive_recommendation` | `normal` | Batched into Huddle | In-App |
| `task_completed` | `low` | No | In-App |

## 3. Deduplication, State, Delivery History & Retries
- **Deduplication:** `dedupe_key` (e.g., `notif:approval_required:{approval_id}` or `notif:broken_links:{domain}:{day}`) stored in Redis (`EX 3600`–`86400`). Suppressed duplicates increment `occurrence_count` on the existing `notifications` row.
- **Read/Unread & Ack State:** `status enum ('unread', 'read', 'archived', 'dismissed')`, `read_at`, `acted_at`.
- **Delivery History & Retry:** `notification_deliveries` tracks each channel attempt (`channel`, `status: pending|sent|failed`, `attempt_count`, `last_error`). Failed external deliveries (Email/Web Push) retry via `arq` with backoff `[30s, 120s, 600s]`.
- **API Endpoints:**
  - `GET /api/v1/notifications?status=unread&priority=high`
  - `POST /api/v1/notifications/{id}/read`
  - `POST /api/v1/notifications/read-all`
  - `GET/PUT /api/v1/notifications/preferences`
