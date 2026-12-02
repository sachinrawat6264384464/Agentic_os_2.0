"""n8n HMAC/Idempotency, Huddle, Notifications, Proactive, Dynamic Agents & Governance Tests."""

import json
import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.core.security import canonical_payload_hash, sign_hmac
from app.db.models import Agent, Approval, Base, Task
from app.db.session import seed_core_workforce
from app.dynamic_agents.creator import activate_approved_department, propose_dynamic_department
from app.governance.service import decide_approval, emergency_stop_all
from app.huddle.service import generate_daily_huddle
from app.n8n.client import process_inbound_n8n_event, verify_approval_for_execution
from app.proactive.engine import evaluate_proactive_event


def _make_db() -> Session:
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    db = sessionmaker(bind=eng)()
    seed_core_workforce(db)
    return db


def test_n8n_hmac_idempotency_and_approval_toctou_gate() -> None:
    db = _make_db()
    cfg = Settings(n8n_webhook_secret="n8n-test-secret")
    payload = {"idempotency_key": "wf-eml-01:msg-1", "workflow_id": "WF-EML-01", "execution_id": "ex-1", "payload": {}}
    raw = json.dumps(payload).encode("utf-8")
    ts = str(int(time.time()))
    sig = sign_hmac(cfg.n8n_webhook_secret, int(ts), raw)

    ok1, msg1, _ = process_inbound_n8n_event(db, raw, ts, sig, payload, cfg)
    ok2, msg2, _ = process_inbound_n8n_event(db, raw, ts, sig, payload, cfg)
    assert ok1 is True and msg1 == "accepted"
    assert ok2 is True and msg2 == "duplicate_ignored"

    # Approval payload_hash TOCTOU protection
    t = Task(department_key="email", agent_id="dept_email", description="Send")
    db.add(t)
    db.flush()
    orig_payload = {"to": "client@acme.com", "body": "Approved text"}
    p_hash = canonical_payload_hash({"action_type": "send_email", "payload": orig_payload})
    from datetime import UTC, datetime, timedelta

    appr = Approval(
        task_id=t.id,
        agent_id="dept_email",
        action_type="send_email",
        summary="Send",
        payload_preview=orig_payload,
        payload_hash=p_hash,
        status="pending",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    db.add(appr)
    db.commit()

    assert verify_approval_for_execution(db, appr.id, "send_email", orig_payload)[0] is False
    decide_approval(db, appr.id, "approved")
    assert verify_approval_for_execution(db, appr.id, "send_email", orig_payload)[0] is True
    # Tampered payload fails even after approval
    tampered = {"to": "attacker@evil.com", "body": "Approved text"}
    assert verify_approval_for_execution(db, appr.id, "send_email", tampered) == (False, "payload_hash_mismatch")


def test_daily_huddle_and_proactive_cooldown() -> None:
    db = _make_db()
    t = Task(department_key="research", agent_id="dept_research", description="Done", status="completed")
    from datetime import UTC, datetime

    t.completed_at = datetime.now(UTC)
    db.add(t)
    db.commit()

    huddle = generate_daily_huddle(db)
    assert huddle.snapshot_json["tasks_completed"] == 1
    assert huddle.snapshot_json["keyword_opportunities"] == "unavailable"

    ev1 = evaluate_proactive_event(db, "broken_links_spike", "WF-SEO-02", "example.com", "12 broken links")
    ev2 = evaluate_proactive_event(db, "broken_links_spike", "WF-SEO-02", "example.com", "12 broken links")
    assert ev1["notified"] is True
    assert ev2["status"] == "suppressed_cooldown"


def test_dynamic_department_approval_gate_and_emergency_stop() -> None:
    db = _make_db()
    prop = propose_dynamic_department(
        db,
        "Social Media Marketing",
        "Manage Instagram, LinkedIn and X content drafts",
        channels=["instagram", "linkedin", "x"],
    )
    dept_key = prop["department_key"]
    with pytest.raises(PermissionError):
        activate_approved_department(db, dept_key)

    from uuid import UUID

    decide_approval(db, UUID(prop["approval_id"]), "approved")
    act = activate_approved_department(db, dept_key)
    assert act["status"] == "active"
    assert db.get(Agent, act["agent_id"]) is not None

    stop = emergency_stop_all(db)
    assert stop["paused_agents"] >= 10
