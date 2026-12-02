# 19 — Dynamic Agent Creation System

> **Implementation Status:** **Planned (Phase P10)** — Baseline static 9-agent registry lands in P1–P2; natural-language department & agent creation lands in P10.

## 1. End-to-End Creation Pipeline (13-Step Gated Flow)

When the Owner says: *"Create a Social Media Marketing Department with Instagram, LinkedIn and X management capabilities"*, the Manager never auto-activates an unrestricted agent. Every step below is mandatory:

```mermaid
flowchart TD
    A["1. Owner NL Request"] --> B["2. Manager Parses Intent & Checks Existing Depts"]
    B --> C["3. Load Department Template"]
    C --> D["4. Draft Proposal: Dept, Agents, Skills, Tools, n8n Specs"]
    D --> E["5. Assign Least-Privilege Permissions & Approval Gates"]
    E --> F["6. Generate YAML AgentSpec + Test Scenarios"]
    F --> G["7. Static Validation & Schema Check (status=draft)"]
    G --> H["8. Run Dry-Run Mock Tests in Sandbox"]
    H --> I{"9. Validation Passed?"}
    I -- No --> D
    I -- Yes --> J["10. Compute Proposal payload_hash & Notify Owner"]
    J --> K{"11. Owner Approves?"}
    K -- Reject --> L["Archive Proposal (status=rejected)"]
    K -- Approve --> M["12. Register Dept + Agent v1.0.0 in Postgres"]
    M --> N["13. Enable Agent (status=active) & Health Probe"]
```

### Detailed Step Responsibilities
1. **Understand Requirement:** Manager (`mgr_central`) extracts domain, channels (Instagram/LinkedIn/X), external side effects (publishing/posting = mandatory approval), and data sensitivity.
2. **Generate Department Proposal:** Produces structured `DepartmentProposal` JSON stored in `dynamic_departments` (`status='proposed'`).
3. **Define Responsibilities:** Clear `in_scope` and `out_of_scope` boundaries to prevent overlap with existing 8 departments.
4. **Design Specialized Agents:** E.g., `dept_social_strategist` (content calendar/research) and `dept_social_publisher` (drafting + approval-gated posting).
5. **Identify Required Skills:** Searches `skills_index` (Qdrant) for existing skills (`content_writing`, `report_generation`) and flags missing skills (`social_post_formatting`) as `draft` skills requiring the Doc 20 pipeline.
6. **Identify Tools & Integrations:** Declares exact HTTP adapters or MCP tools (`fetch.get_url`); marks missing OAuth credentials (`LINKEDIN_TOKEN`, `META_IG_TOKEN`, `X_API_KEY`) as `pending_credentials`.
7. **Design n8n Workflows:** Generates a **workflow specification** (`WF-SOC-01` etc.) following Doc 21 standards—never auto-imports unverified JSON or bypasses credential setup.
8. **Define Permissions & Security Policies:** Applies default-deny template (`publish_content: requires_approval=True`, `max_steps=8`, `max_cost_usd=0.25`, domain allowlist).
9. **Generate Agent Configuration Files:** Writes `agents/dynamic/<dept>/<agent_id>/agent.yaml` (validated against `AgentSpec` Pydantic model) and `system_prompt.md` (with `<untrusted_data>` guardrails injected automatically).
10. **Generate Testing Scenarios:** Generates at least 3 mock tests (happy path, missing credential path, prompt-injection defense test).
11. **Validate Complete Configuration:** Runs `AgentConfigValidator` (schema, permission ceiling check, skill existence check, mock test execution).
12. **Present Proposal to Owner:** Emits `ApprovalRequest` (`action_type="activate_agent"`) with full diff, permissions summary, and `payload_hash`.
13. **Activate After Approval:** Only upon Owner approval (matching `payload_hash`) does `AgentRegistryService` flip `status='active'` and register the agent with the Manager router.

## 2. Dynamic Agent Registry & `AgentSpec` Schema

```yaml
# Example generated agents/dynamic/social_media/dept_social_media/agent.yaml
id: dept_social_media
version: "1.0.0"
department: social_media
role: "Social Media Content & Publishing Coordinator"
status: pending_approval # draft -> pending_approval -> active -> paused -> retired
llm_profile:
  provider: ollama
  model: qwen2.5:3b
  temperature: 0.3
  max_tokens: 1500
skills:
  - content_writing
  - trend_analysis
mcp_allowlist:
  - fetch.get_url
permissions:
  read_web: true
  draft_post: true
  publish_content: approval_required
  delete_data: forbidden
limits:
  max_steps: 8
  timeout_s: 180
  max_cost_usd: 0.20
retry:
  max_attempts: 2
  backoff_s: [10, 30]
```

## 3. Department Templates

To keep dynamic generation reliable even on smaller local Ollama models (3B/4B), the Manager selects from 4 deterministic base templates before customizing:
1. `template_research_monitor` (read-only web/API monitoring + reports)
2. `template_comms_channel` (inbound webhook + classification + draft + approval-gated send)
3. `template_content_publisher` (drafting + SEO/style check + approval-gated publish)
4. `template_ops_analyzer` (read-only DB/repo/metric analysis + huddle reporting)

## 4. Lifecycle, Versioning, Health, Retirement & Rollback

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> validated : schema + mock tests pass
    validated --> pending_approval : ApprovalRequest created
    pending_approval --> active : Owner approves (payload_hash match)
    pending_approval --> rejected : Owner rejects / expires
    active --> paused : Owner kill-switch or health degraded
    paused --> active : Owner resumes
    active --> retired : Owner retires / superseded
    retired --> active : Rollback to prior version
```

- **Agent Versioning (`agent_versions` table):** Every config/prompt/permission edit creates an immutable SemVer row (`1.0.0` → `1.0.1`) with `config_sha256`. Active pointer references a single version.
- **Health Monitoring:** Tracks rolling 24h `success_rate`, `avg_latency_ms`, `error_streak`, and `prompt_injection_blocks`. If `error_streak >= 5`, scheduler auto-pauses the agent (`status='paused'`) and sends a `Security/Health Alert` notification.
- **Permissions Ceiling:** Dynamically created agents can **never** receive `admin`, `grant_permissions`, `unscoped_filesystem`, or `unapproved_external_send`.
- **Retirement & Rollback:** Retiring sets `status='retired'` (preserves historical `tasks` & `audit_log` FKs). Rolling back switches `active_version_id` in PostgreSQL to the previous verified `agent_versions` row and reloads the Manager's in-memory router.
