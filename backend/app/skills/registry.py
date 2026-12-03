"""Skills Registry, Quarantine->Approval->Enable lifecycle, Sandbox, and Qdrant index."""

import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml
from sqlalchemy.orm import Session

from app.core.security import canonical_payload_hash
from app.db.models import Approval, Skill, SkillApproval, SkillExecution, SkillImport, SkillVersion
from app.skills.scanner import compute_directory_sha256, parse_skill_markdown, scan_skill_folder

BASELINE_23_SKILLS: list[tuple[str, str]] = [
    ("planning", "Decompose owner goals into ordered, dependency-aware execution plans."),
    ("task_decomposition", "Break complex objectives into concrete department subtasks."),
    ("task_delegation", "Route typed TaskEnvelopes to specialized department agents."),
    ("web_research", "Gather multi-source web evidence with citation URLs and checked dates."),
    ("source_verification", "Verify primary documentation dates, authority, and consistency."),
    ("data_extraction", "Extract clean structured JSON records from unstructured text or HTML."),
    ("data_analysis", "Perform deterministic statistical and comparative analysis on datasets."),
    ("seo_auditing", "Inspect HTML metadata, canonical tags, broken links, and GEO/AEO schema."),
    ("keyword_research", "Discover and cluster keywords without fabricating volume metrics."),
    ("email_analysis", "Classify inbound emails and extract intent inside <untrusted_data> guards."),
    ("linkedin_analysis", "Analyze LinkedIn trends, new tech topics, and draft approval-gated posts."),
    ("content_writing", "Author concise reports, briefs, and structured markdown outputs."),
    ("code_review", "Review code diffs for correctness, security, and maintainability."),
    ("debugging", "Diagnose runtime failures, stack traces, and reproducible root causes."),
    ("report_generation", "Compile grounded operational reports strictly from DB records."),
    ("memory_retrieval", "Query Qdrant collections with department and trust-level filters."),
    ("document_analysis", "Summarize PDF, Markdown, and structured specification files safely."),
    ("scheduling", "Create and manage recurring cron and delayed scheduler jobs."),
    ("notification", "Dispatch deduplicated priority notifications across owner channels."),
    ("self_evaluation", "Verify agent outputs against acceptance rules before reporting."),
    ("workflow_execution", "Trigger and track HMAC-signed n8n automation workflows."),
    ("followup_management", "Track pending approvals, deadlines, and client follow-up states."),
    ("proactive_triage", "Score inbound events for urgency and propose owner actions."),
]


def render_skill_md(name: str, description: str) -> str:
    """Render a compliant 14-section SKILL.md template."""
    return (
        f"---\nname: {name}\ndescription: {description}\nversion: \"1.0.0\"\n---\n\n"
        f"# {name}\n\n"
        f"## 1. Name\n{name}\n\n"
        f"## 2. Purpose\n{description}\n\n"
        f"## 3. Description\n{description}\n\n"
        "## 4. When to Use\nWhen a task matches this capability.\n\n"
        "## 5. When Not to Use\nWhen external side effects lack Owner approval.\n\n"
        "## 6. Inputs\nStructured TaskEnvelope inputs JSON.\n\n"
        "## 7. Outputs\nValidated AgentResult JSON.\n\n"
        "## 8. Execution Instructions\nFollow steps strictly; wrap untrusted inputs.\n\n"
        "## 9. Required Tools\nSpecified in metadata.yaml.\n\n"
        "## 10. Permissions\nLeast-privilege declared in metadata.yaml.\n\n"
        "## 11. Dependencies\nNone.\n\n"
        "## 12. Failure Conditions\nMissing inputs, timeout, or permission denial.\n\n"
        "## 13. Validation Rules\nVerify schema and non-fabricated metrics.\n\n"
        "## 14. Examples\nInput: task description -> Output: structured result.\n"
    )


def seed_baseline_skills(db: Session, skills_root: Path) -> int:
    """Materialize and register the 23 baseline skills if missing."""
    enabled_dir = skills_root / "enabled"
    enabled_dir.mkdir(parents=True, exist_ok=True)
    created = 0
    for name, desc in BASELINE_23_SKILLS:
        folder = enabled_dir / name / "1.0.0"
        if not folder.exists():
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "SKILL.md").write_text(render_skill_md(name, desc), encoding="utf-8")
            (folder / "metadata.yaml").write_text(
                yaml.safe_dump(
                    {
                        "name": name,
                        "version": "1.0.0",
                        "source_type": "custom",
                        "permissions": ["read_task_context"],
                        "sandbox": {"allow_network": False, "timeout_s": 15},
                    }
                ),
                encoding="utf-8",
            )
        sha = compute_directory_sha256(folder)
        if db.query(Skill).filter_by(name=name).first() is None:
            sk = Skill(name=name, description=desc, source_type="custom", status="enabled")
            db.add(sk)
            db.flush()
            ver = SkillVersion(
                skill_id=sk.id,
                version="1.0.0",
                path=str(folder),
                metadata_json={"name": name, "version": "1.0.0"},
                sha256_pin=sha,
            )
            db.add(ver)
            db.flush()
            sk.active_version_id = ver.id
            created += 1
    db.commit()
    return created


def import_quarantined_skill(
    db: Session,
    skill_name: str,
    source_type: str,
    quarantine_folder: Path,
    task_id: UUID,
    source_uri: str = "",
) -> SkillImport:
    """Scan a quarantined skill and create an ApprovalRequest if clean."""
    report = scan_skill_folder(quarantine_folder)
    imp = SkillImport(
        skill_name=skill_name,
        source_type=source_type,
        source_uri=source_uri,
        quarantine_path=str(quarantine_folder),
        scan_report=report,
        scan_passed=bool(report["passed"]),
        sha256_digest=str(report["sha256"]),
        status="validated" if report["passed"] else "rejected_scan",
    )
    db.add(imp)
    db.flush()

    if report["passed"]:
        payload = {"skill_name": skill_name, "sha256": imp.sha256_digest, "import_id": str(imp.id)}
        p_hash = canonical_payload_hash({"action_type": "install_skill", "payload": payload})
        appr = Approval(
            task_id=task_id,
            agent_id="mgr_central",
            action_type="install_skill",
            summary=f"Approve quarantined skill '{skill_name}' ({source_type})",
            payload_preview=payload,
            payload_hash=p_hash,
            status="pending",
            expires_at=datetime.now(UTC) + timedelta(hours=24),
        )
        db.add(appr)
        db.flush()
        db.add(SkillApproval(skill_import_id=imp.id, approval_id=appr.id))
    db.commit()
    return imp


def activate_approved_skill(db: Session, import_id: UUID, skills_root: Path) -> Skill:
    """Promote an Owner-approved quarantined skill into skills/enabled with SHA-256 pinning."""
    imp = db.get(SkillImport, import_id)
    if imp is None or not imp.scan_passed:
        raise ValueError("Skill import not found or failed security scan")

    link = db.query(SkillApproval).filter_by(skill_import_id=import_id).first()
    if link is None:
        raise ValueError("Missing approval record for skill import")
    appr = db.get(Approval, link.approval_id)
    if appr is None or appr.status != "approved":
        raise PermissionError("Skill requires Owner approval before activation")

    q_path = Path(imp.quarantine_path)
    if compute_directory_sha256(q_path) != imp.sha256_digest:
        raise SecurityError("Skill integrity mismatch: files modified after scan")

    meta = yaml.safe_load((q_path / "metadata.yaml").read_text(encoding="utf-8")) or {}
    version = str(meta.get("version", "1.0.0"))
    frontmatter, _ = parse_skill_markdown(q_path / "SKILL.md")
    target = skills_root / "enabled" / imp.skill_name / version
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(q_path, target)

    skill = db.query(Skill).filter_by(name=imp.skill_name).first()
    if skill is None:
        skill = Skill(
            name=imp.skill_name,
            description=str(frontmatter.get("description", "")),
            source_type=imp.source_type,
            status="enabled",
        )
        db.add(skill)
        db.flush()

    ver = SkillVersion(
        skill_id=skill.id,
        version=version,
        path=str(target),
        metadata_json=meta,
        sha256_pin=imp.sha256_digest,
    )
    db.add(ver)
    db.flush()
    skill.active_version_id = ver.id
    skill.status = "enabled"
    imp.status = "registered"
    db.commit()
    return skill


class SecurityError(RuntimeError):
    """Raised on SHA-256 tamper detection."""


def verify_and_load_skill(db: Session, skill_name: str) -> tuple[Skill, str]:
    """Verify SHA-256 pin before returning SKILL.md content."""
    skill = db.query(Skill).filter_by(name=skill_name, status="enabled").first()
    if skill is None or skill.active_version_id is None:
        raise ValueError(f"Skill not enabled: {skill_name}")
    ver = db.get(SkillVersion, skill.active_version_id)
    if ver is None:
        raise ValueError(f"Skill version missing: {skill_name}")
    folder = Path(ver.path)
    actual_sha = compute_directory_sha256(folder)
    if actual_sha != ver.sha256_pin:
        skill.status = "disabled"
        db.commit()
        raise SecurityError(f"SHA-256 pin mismatch for skill {skill_name}; auto-disabled")
    return skill, (folder / "SKILL.md").read_text(encoding="utf-8")


def record_skill_execution(
    db: Session,
    skill_id: UUID,
    task_id: UUID,
    agent_id: str,
    success: bool,
    duration_ms: int,
    agent_rating: int | None = None,
) -> SkillExecution:
    row = SkillExecution(
        skill_id=skill_id,
        task_id=task_id,
        agent_id=agent_id,
        success=success,
        duration_ms=duration_ms,
        agent_rating=agent_rating,
    )
    db.add(row)
    db.commit()
    return row


def find_skills(db: Session, query: str, k: int = 5) -> list[dict[str, Any]]:
    """Keyword + description discovery (Qdrant semantic search layered in memory service)."""
    terms = [t.lower() for t in query.split() if len(t) > 2]
    enabled = db.query(Skill).filter_by(status="enabled").all()
    scored: list[tuple[int, Skill]] = []
    for sk in enabled:
        hay = f"{sk.name} {sk.description}".lower()
        score = sum(1 for t in terms if t in hay)
        scored.append((score, sk))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [
        {"name": sk.name, "description": sk.description, "score": sc}
        for sc, sk in scored[:k]
    ]
