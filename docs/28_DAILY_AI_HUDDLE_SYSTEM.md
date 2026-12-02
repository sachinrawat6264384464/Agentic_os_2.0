# 28 — Daily AI Huddle & Company Intelligence System

> **Implementation Status:** **Planned (Phase P8)** — Triggered daily by n8n `WF-RPT-01` (or manually via `POST /api/v1/huddle/generate`), powered strictly by verified PostgreSQL execution records.

## 1. Grounding Rule (Zero Fabrication)
The `dept_reporting` agent and `mgr_central` **never** query an LLM from memory to answer *"what happened yesterday"*. Every metric is first computed via deterministic SQL aggregation (`HuddleMetricsAggregator`), serialized into a typed `HuddleMetricsSnapshot` JSON, and only then summarized into Hindi/Hinglish/English briefing prose. Any unavailable data source (e.g., unset Keyword API or disconnected WhatsApp) is explicitly labeled `"unavailable"`.

## 2. Generation & Voice Q&A Flow

```mermaid
flowchart TD
    T["08:30 IST: n8n WF-RPT-01 or Owner Request"] --> AGG["Deterministic SQL Aggregator (PostgreSQL)"]
    AGG --> SNAP["Verified HuddleMetricsSnapshot (13 Sections)"]
    SNAP --> SUM["Reporting Agent + Ollama (Hinglish/English Brief)"]
    SUM --> DB["Store huddle_reports (snapshot_json + narrative)"]
    DB --> NOTIF["Central Notification (In-App + Voice Ready)"]
    NOTIF --> QA["Owner Voice / Chat Follow-Up Q&A"]
    QA --> TOOL["Manager Queries huddle_reports + tasks DB"]
```

## 3. Mandatory 13-Section Huddle Schema

| # | Section | Exact PostgreSQL / Source Table | Grounding Check |
|---|---|---|---|
| 1 | Previous day's completed tasks | `tasks WHERE status='completed' AND completed_at >= yesterday` | Exact `COUNT(*)` + task IDs |
| 2 | Pending tasks | `tasks WHERE status IN ('queued','planning','running')` | Exact `COUNT(*)` + priorities |
| 3 | Failed tasks | `tasks WHERE status='failed' AND updated_at >= yesterday` | Error code + retry count |
| 4 | Important emails | `email_records WHERE priority IN ('high','urgent')` | Metadata + summary only |
| 5 | Important WhatsApp messages | `whatsapp_messages WHERE priority IN ('high','urgent')` | Metadata + summary only |
| 6 | Research findings | `research_reports WHERE created_at >= yesterday` | Report IDs + source URLs |
| 7 | SEO findings | `seo_audits` / `workflow_executions` (`WF-SEO-*`) | Broken links / schema deltas |
| 8 | Keyword opportunities | `agent_executions` (`dept_keyword`) | Shows `"unavailable"` if no provider |
| 9 | Development updates | `agent_executions` (`dept_dev`) + GitHub read-only check | Build/PR status only |
| 10 | Business opportunities | `proactive_events` / `agent_executions` (`dept_business`) | Lead/opportunity count |
| 11 | Upcoming deadlines | `tasks WHERE deadline BETWEEN now() AND now() + interval '48 hours'` | Sorted by urgency |
| 12 | Recommended priorities | `mgr_central` ranking over sections 2, 3, 11 | References real `task_id`s |
| 13 | Tasks requiring Owner approval | `approvals WHERE status='pending'` | Direct Approve/Reject links |

## 4. Voice Huddle Follow-Up Example
- **Owner (Voice):** *"Aaj meri company mein kya kya hua?"*
- **Manager (TTS Stream from `huddle_reports`):** *"Aaj Research Department ne 2 reports complete ki hain, Email Department ko 3 high-priority client emails mile hain, aur 1 approval pending hai. Kya main pending email draft padh kar sunaun?"*
- **Follow-up:** Context stays bound to `huddle_report_id`; asking *"Kaunse 3 emails?"* queries `email_records` by the IDs cached in `huddle_reports.snapshot_json`.
