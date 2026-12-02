"""Skills Quarantine/SHA-256, Scoped MCP, and Scheduler Dependency/Recovery Tests."""

from pathlib import Path

import pytest
import yaml
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db.models import AgentMcpPermission, Base, Task, TaskDependency
from app.db.session import seed_core_workforce
from app.governance.service import decide_approval
from app.mcp.client import ScopedMcpClient, validate_public_http_url, validate_readonly_sql
from app.mcp.server import handle_rpc_request
from app.scheduler.manager import (
    cancel_task_tree,
    fetch_next_ready_job,
    recover_stalled_jobs,
    schedule_task_job,
)
from app.skills.registry import (
    SecurityError,
    activate_approved_skill,
    import_quarantined_skill,
    render_skill_md,
    verify_and_load_skill,
)


def _make_db() -> Session:
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    db = sessionmaker(bind=eng)()
    seed_core_workforce(db)
    return db


def test_skill_quarantine_blocks_malicious_and_pins_clean(tmp_path: Path) -> None:
    db = _make_db()
    skills_root = tmp_path / "skills"

    # Malicious skill rejected by AST scanner
    bad_dir = skills_root / "_quarantine" / "evil_skill"
    bad_dir.mkdir(parents=True)
    (bad_dir / "SKILL.md").write_text(render_skill_md("evil_skill", "bad"), encoding="utf-8")
    (bad_dir / "metadata.yaml").write_text(yaml.safe_dump({"name": "evil_skill", "version": "1.0.0"}), encoding="utf-8")
    (bad_dir / "implementation.py").write_text("import subprocess\nsubprocess.run(['whoami'])\n", encoding="utf-8")

    t = Task(department_key="management", agent_id="mgr_central", description="Import skill")
    db.add(t)
    db.flush()
    bad_imp = import_quarantined_skill(db, "evil_skill", "community", bad_dir, t.id)
    assert bad_imp.scan_passed is False
    assert bad_imp.status == "rejected_scan"

    # Clean skill requires Owner approval, then detects tampering on load
    good_dir = skills_root / "_quarantine" / "clean_skill"
    good_dir.mkdir(parents=True)
    (good_dir / "SKILL.md").write_text(render_skill_md("clean_skill", "Safe skill"), encoding="utf-8")
    (good_dir / "metadata.yaml").write_text(yaml.safe_dump({"name": "clean_skill", "version": "1.0.0"}), encoding="utf-8")

    good_imp = import_quarantined_skill(db, "clean_skill", "custom", good_dir, t.id)
    assert good_imp.scan_passed is True
    with pytest.raises(PermissionError):
        activate_approved_skill(db, good_imp.id, skills_root)

    from app.db.models import SkillApproval

    link = db.query(SkillApproval).filter_by(skill_import_id=good_imp.id).first()
    assert link is not None
    decide_approval(db, link.approval_id, "approved")
    sk = activate_approved_skill(db, good_imp.id, skills_root)
    assert sk.status == "enabled"

    # Verify load succeeds, then tamper with enabled file -> SecurityError & auto-disable
    _, body = verify_and_load_skill(db, "clean_skill")
    assert "clean_skill" in body
    (skills_root / "enabled" / "clean_skill" / "1.0.0" / "SKILL.md").write_text("tampered!", encoding="utf-8")
    with pytest.raises(SecurityError):
        verify_and_load_skill(db, "clean_skill")


def test_mcp_permissions_path_jail_and_readonly_sql(tmp_path: Path) -> None:
    db = _make_db()
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "notes.txt").write_text("hello", encoding="utf-8")
    cfg = Settings(workspace_dir=str(ws))
    mcp = ScopedMcpClient(cfg)

    with pytest.raises(PermissionError):
        mcp.read_workspace_file(db, "dept_email", "notes.txt")

    db.add(AgentMcpPermission(agent_id="dept_email", mcp_tool_name="filesystem.read_file"))
    db.commit()
    assert mcp.read_workspace_file(db, "dept_email", "notes.txt")["content"] == "hello"

    with pytest.raises(PermissionError):
        mcp.read_workspace_file(db, "dept_email", "../secret.txt")

    assert validate_readonly_sql("SELECT id FROM tasks")[0] is True
    assert validate_readonly_sql("SELECT 1; COMMIT; DROP TABLE tasks")[0] is False
    assert validate_readonly_sql("DELETE FROM tasks")[0] is False

    assert validate_public_http_url("http://127.0.0.1:18000/health")[0] is False
    assert validate_public_http_url("http://169.254.169.254/latest")[0] is False
    assert validate_public_http_url("http://localhost:5433")[0] is False

    rpc_init = handle_rpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert rpc_init["result"]["serverInfo"]["name"] == "agentic-os-mcp"
    rpc_tools = handle_rpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert len(rpc_tools["result"]["tools"]) == 3


def test_scheduler_dependencies_recovery_and_cancel() -> None:
    db = _make_db()
    t1 = Task(department_key="research", agent_id="dept_research", description="Step 1", priority="normal")
    t2 = Task(department_key="seo", agent_id="dept_seo", description="Step 2", priority="urgent")
    db.add_all([t1, t2])
    db.flush()
    db.add(TaskDependency(task_id=t2.id, depends_on_id=t1.id))
    db.commit()

    j1 = schedule_task_job(db, t1)
    j2 = schedule_task_job(db, t2)
    assert j1.id != j2.id

    # t2 has higher priority but must wait for t1
    next_job = fetch_next_ready_job(db, "worker-1")
    assert next_job is not None and next_job.task_id == t1.id

    # Simulate stale expired lock -> recover_stalled_jobs requeues
    from datetime import UTC, datetime, timedelta

    next_job.locked_until = datetime.now(UTC) - timedelta(minutes=10)
    db.commit()
    rec = recover_stalled_jobs(db)
    assert rec["requeued"] == 1

    # Cancel task tree
    res = cancel_task_tree(db, t1.id)
    assert res["cancelled"] >= 1
