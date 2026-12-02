# 23 — Proactive Intelligence System

> **Implementation Status:** **Planned (Phase P9)** — Runs on top of n8n event triggers (P5–P6) and the Central Notification System (Doc 25).

## 1. End-to-End Proactive Pipeline

Every proactive signal follows this exact 9-stage pipeline:

```mermaid
flowchart LR
    E1["1. Event Detection"] --> E2["2. Context Retrieval"]
    E2 --> E3["3. Importance Scoring"]
    E3 --> E4{"Score >= Threshold?"}
    E4 -- No --> LOG["Log Silently (Audit)"]
    E4 -- Yes --> E5["4. Manager Evaluation"]
    E5 --> E6["5. Action Proposal"]
    E6 --> E7["6. Owner Notification"]
    E7 --> E8{"7. Approval Required?"}
    E8 -- Yes --> WAIT["Wait Owner Decision"]
    WAIT -- Approved --> E9["8. Execute + 9. Audit Log"]
    E8 -- No --> E9
```

## 2. Proactive Event Catalog & Policies

| Event Type | Detector Source | Context Retrieved | Scoring Factors (`0–100`) | Proposed Action | Approval Required? |
|---|---|---|---|---|---|
| Important client email | `WF-EML-05` | Prior email summaries, client tier in PG | Sender VIP (+40), deadline (+30), sentiment (+20) | Draft reply via `dept_email` | Draft: No / **Send: Yes** |
| Critical WhatsApp message | `WF-WA-05` | Contact lookup + recent thread summary | Urgent keywords (+40), client (+35) | Draft reply via `dept_whatsapp` | Draft: No / **Send: Yes** |
| Broken links spike on site | `WF-SEO-02` | Previous `seo_audits` baseline | Broken count delta >= 5 (+50), homepage (+30) | Run full `dept_seo` diagnostic + report | No (read-only) |
| Relevant tech trend | `WF-RES-02` | Tracked stack in `knowledge` (Qdrant) | Stack match (+40), breaking/security (+40) | Summarize impact brief | No |
| GitHub repo failing build | GitHub webhook / poll | Repo metadata via read-only GitHub MCP | `main` branch fail (+60), recent commit (+20) | `dept_dev` analyzes failure logs & suggests patch | **Merge/Fix PR: Yes** |
| Approaching deadline | Scheduler tick (15m) | `tasks` where `deadline - now < 4h` | Priority urgent (+40), % incomplete (+40) | Alert Owner + suggest reprioritization | No |
| Missing scheduled report | `WF-RPT-*` watchdog | `daily_reports` / `workflow_executions` | Expected window missed > 30m (+70) | Trigger backup generation + notify | No |
| Task stuck | `WF-MGR-10` sweeper | `tasks.updated_at` & lock status | Stalled > 2x timeout (+65) | Retry/reassign or escalate | No |
| Business opportunity | `dept_research` / `dept_business` | Market & lead history | High fit score (+50), freshness (+30) | Draft outreach proposal | **Outbound: Yes** |

## 3. Noise Reduction: Anti-Spam, Deduplication & False-Alarm Prevention

1. **Deterministic Fingerprinting:** Each `proactive_events` row computes `fingerprint = sha256(event_type + entity_id + date_bucket)` with a configurable **cooldown window** (e.g., broken-link spike alerts max once per 12h per domain; approaching deadline alerts once at 4h and once at 1h).
2. **Two-Stage Scoring (Zero LLM Waste on Noise):**
   - *Stage 1 (Python Heuristic Rules):* Filters obvious noise (`score < 35`) using deterministic metadata rules without calling Ollama.
   - *Stage 2 (Manager Evaluation):* Only events scoring `>= 35` invoke `mgr_central` with retrieved context (`Qdrant` + `PG`) to compute final `importance_score` and draft a concise `ActionProposal`.
3. **Quiet Hours & Digest Batching:** Non-critical (`score 35–69`) events during Owner quiet hours (e.g., `22:30–07:30 IST`) are batched into the **Daily AI Huddle** instead of firing real-time popups. Only `score >= 80` (`urgent` / `security_alert`) interrupts immediately.
4. **Feedback Loop:** Owner dismissals (`"not useful"`) adjust sender/rule weights in `event_subscriptions` to prevent recurring false alarms.
