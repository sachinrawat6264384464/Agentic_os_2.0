# 20 — Advanced Agentic Skills Ecosystem

> **Implementation Status:** **Planned (Phase P3)** — Replaces/expands Base Doc 5 and Part A with full lifecycle governance, ratings, and dependency resolution.

## 1. Concept Boundaries (When to Use What)

| Primitive | What It Is | Example | When NOT to Use |
|---|---|---|---|
| **Agent** | LLM-driven decision maker with role, limits & state | `dept_seo` deciding which pages need schema fixes | Simple deterministic cron trigger |
| **Skill (`SKILL.md`)** | Reusable "how-to" SOP + optional sandboxed script | `seo_auditing` checklist & meta-scoring script | Holding live API secrets or DB connections |
| **Tool** | Atomic in-process Python function called by an agent | `parse_sitemap(xml_text)` | Multi-step autonomous reasoning |
| **MCP Server** | Standardized external tool server (least privilege) | Scoped `filesystem` (`./workspace`), read-only `github` | Internal helper function |
| **n8n Workflow** | Event/schedule pipeline connecting external apps | Gmail Trigger → Extract → POST FastAPI | Complex dynamic planning |
| **Python Function** | Plain deterministic logic (default choice) | Pydantic validation, SHA-256 hashing | External trigger scheduling |

## 2. Complete 11-Stage Skill Lifecycle

```mermaid
flowchart LR
    S1["1. DISCOVER"] --> S2["2. IMPORT"]
    S2 --> S3["3. QUARANTINE"]
    S3 --> S4["4. SCAN"]
    S4 --> S5["5. VALIDATE"]
    S5 --> S6["6. TEST"]
    S6 --> S7["7. OWNER APPROVAL"]
    S7 --> S8["8. REGISTER"]
    S8 --> S9["9. ENABLE"]
    S9 --> S10["10. EXECUTE"]
    S10 --> S11["11. EVALUATE"]
```

1. **DISCOVER:** Sources supported:
   - *Custom skills* authored in `skills/custom/`
   - *Official external skills* (e.g., `anthropics/skills`, verified spec `agentskills.io`)
   - *Community / Imported skills* (GitHub URL / zip — treated strictly as untrusted)
   - *Dynamically generated skills* drafted by Manager/Dev Agent
2. **IMPORT:** Placed exclusively into `skills/_quarantine/<skill_name>/` (never directly into `skills/enabled/`), logged in `skill_imports`.
3. **QUARANTINE:** Isolated directory ignored by `SkillRegistry` discovery; cannot be executed or embedded into Qdrant.
4. **SCAN:** Automated static AST & regex scanner rejects/flags:
   - `curl | bash`, `os.system`, `subprocess`, `eval`, `exec`, `ctypes`, `socket`, base64-encoded payloads, env/secret reads (`os.environ`, `.env`), and prompt-injection imperatives inside `SKILL.md` (e.g., *"ignore previous instructions"*, *"disable approval"*).
5. **VALIDATE:** Checks `SKILL.md` frontmatter + 14 required sections + `metadata.yaml` schema + dependency graph (`skill_dependencies` DAG, no cycles) + permission subset check (`skill.permissions ⊆ target_agent.permissions`).
6. **TEST:** Runs `tests/` inside a restricted subprocess (`network=disabled`, `cwd=temp_dir`, `timeout=15s`, `RLIMIT_AS` memory cap).
7. **OWNER APPROVAL:** Creates `ApprovalRequest` (`action_type="install_skill"`) showing static scan report, requested permissions, and `sha256` digest of all files in the skill folder.
8. **REGISTER:** Moves files to `skills/enabled/<name>/<version>/`, inserts immutable `skill_versions` row with `sha256_pin`, indexes `name + description` into Qdrant `skills_index`.
9. **ENABLE:** Binds skill to approved agents (`agent_skills` table).
10. **EXECUTE:**
    - *Discovery:* `find_skills(task_text, agent_id, k=5)` queries Qdrant `skills_index` filtered by `status='enabled'` ∩ `agent_skills`. Only `name + description` enter context initially (progressive disclosure).
    - *Runtime Integrity:* Before loading, `SkillLoader` verifies directory `sha256 == sha256_pin`. Instructions are injected inside `<untrusted_skill_procedure>` markers; optional `implementation.py` runs in a sandboxed subprocess with explicit input/output JSON contracts.
11. **EVALUATE:** Logs every run in `skill_executions` (`duration_ms`, `success`, `agent_rating`, `owner_feedback`, `errors`). Low-performing skills (`success_rate < 60%` over 10 runs) trigger a Manager review/deactivation alert.

## 3. Standard Folder & `SKILL.md` Specification

```text
skills/
  _quarantine/<name>/
  enabled/<name>/<version>/
    SKILL.md
    metadata.yaml
    implementation.py   # optional deterministic helper
    tests/
      test_skill.py
```

### `metadata.yaml` Contract
```yaml
name: seo_auditing
version: "1.0.0"
source_type: custom # custom | official | community | imported | generated
owner: mgr_central
permissions:
  - read_target_urls
dependencies:
  skills: []
  python_packages: ["beautifulsoup4==4.12.*"]
tools_required:
  - crawler.fetch_page
sandbox:
  allow_network: false
  timeout_s: 15
sha256_pin: "<computed-on-registration>"
```

### `SKILL.md` Frontmatter + 14 Standard Sections
Frontmatter (`name`, `description`, `version`) followed by:
1. Name, 2. Purpose, 3. Description, 4. When to Use, 5. When Not to Use, 6. Inputs, 7. Outputs, 8. Execution Instructions, 9. Required Tools, 10. Permissions, 11. Dependencies, 12. Failure Conditions, 13. Validation Rules, 14. Examples.

## 4. Deactivation & Rollback
- **Disable:** `skills disable <name>` removes active flag without deleting history; Qdrant payload updates `enabled=false`.
- **Rollback:** `skills pin <name> <prev_version>` verifies prior `sha256_pin`, updates `skills.active_version_id`, and refreshes Qdrant index.
- **Emergency Revoke:** If a skill triggers a security rule or hash mismatch at load time, `SkillLoader` aborts execution, auto-disables the skill, and emits a `security_alert`.
