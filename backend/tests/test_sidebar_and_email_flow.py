"""Sidebar API parity and Email inbox query / n8n email.received tests."""

from collections.abc import Coroutine
from pathlib import Path
from typing import Any, TypeVar

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.auth import AuthRequest, register
from app.api.v1.core_routes import (
    ChatRequest,
    chat_with_manager,
    list_agents,
    list_approvals,
    list_audit_logs,
    list_departments,
    list_emails,
    list_linkedin_posts,
    list_mcp_connections,
    list_mcp_permissions,
    list_notifications,
    list_research,
    list_skills,
    list_tasks,
    list_workflow_runs,
    llm_usage_summary,
)
from app.contracts.messages import TaskAssignment, TaskEnvelope
from app.db.models import Approval, Base, EmailRecord, LinkedInPost, ResearchReport, Task
from app.db.session import seed_core_workforce
from app.llm.provider import LlmResponse
from app.skills.registry import seed_baseline_skills

T = TypeVar("T")


def _run_coro(coro: Coroutine[Any, Any, T]) -> T:
    try:
        coro.send(None)
    except StopIteration as stop:
        return stop.value  # type: ignore[return-value]
    raise RuntimeError("Coroutine yielded unexpectedly")


class FakeLlm:
    async def chat(
        self,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> LlmResponse:
        return LlmResponse(content="Verified response", model="qwen2.5:1.5b", provider="ollama")

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2] for _ in texts]


def _setup_db(tmp_path: Path) -> Session:
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    db = sessionmaker(bind=eng)()
    seed_core_workforce(db)
    seed_baseline_skills(db, tmp_path / "skills")
    return db


def test_all_sidebar_backend_data_endpoints(tmp_path: Path) -> None:
    db = _setup_db(tmp_path)
    reg = register(AuthRequest(email="owner@test.local", password="OwnerPassword123!"), db)
    claims = {"sub": reg["id"], "role": "owner"}

    assert len(list_agents(claims, db)) == 9
    assert len(list_departments(claims, db)) == 9
    assert len(list_skills(claims, db)) == 23
    assert len(list_mcp_connections(claims, db)) == 4
    assert len(list_mcp_permissions(claims, db)) >= 8
    assert isinstance(list_tasks(None, claims, db), list)
    assert isinstance(list_approvals(claims, db), list)
    assert isinstance(list_workflow_runs(claims, db), list)
    assert isinstance(list_emails(claims, db), list)
    assert isinstance(list_linkedin_posts(claims, db), list)
    assert isinstance(list_research(claims, db), list)
    assert isinstance(list_notifications(claims, db), list)
    assert isinstance(list_audit_logs(claims, db), list)
    assert isinstance(llm_usage_summary(claims, db), list)


def test_email_latest_inbox_query_and_no_fabrication(tmp_path: Path, monkeypatch: Any) -> None:
    from app.config import get_settings

    monkeypatch.setenv("AWF_EMAIL_ADDRESS", "")
    monkeypatch.setenv("AWF_EMAIL_APP_PASSWORD", "")
    get_settings.cache_clear()

    db = _setup_db(tmp_path)
    reg = register(AuthRequest(email="owner@test.local", password="OwnerPassword123!"), db)
    claims = {"sub": reg["id"], "role": "owner"}
    llm = FakeLlm()

    # When 0 emails exist in DB and IMAP unconfigured, Manager gives honest status (no fabricated emails)
    res_empty = _run_coro(
        chat_with_manager(ChatRequest(message="mere latest email kya hai"), claims=claims, db=db, llm=llm)
    )
    assert res_empty["department"] == "email"
    assert res_empty["status"] == "completed"
    assert "0 emails" in res_empty["reply"] or "connect nahi" in res_empty["reply"]

    # Insert an authentic inbound email record (simulating n8n WF-EML-01 sync)
    db.add(
        EmailRecord(
            gmail_message_id="gmail-real-001",
            sender="client@company.in",
            subject_summary="Project kickoff call tomorrow",
            classification="client_inquiry",
            priority="high",
        )
    )
    db.commit()

    res_found = _run_coro(
        chat_with_manager(ChatRequest(message="latest email batao"), claims=claims, db=db, llm=llm)
    )
    assert res_found["department"] == "email"
    assert "client@company.in" in res_found["reply"]
    assert "Project kickoff call tomorrow" in res_found["reply"]

    # Reply draft without explicit sender fails cleanly
    from app.agents.email_agent import EmailAgent

    bad_draft = _run_coro(
        EmailAgent(llm=llm).execute(
            db,
            TaskAssignment(
                envelope=TaskEnvelope(
                    department="email",
                    assigned_agent_id="dept_email",
                    description="Draft a reply email",
                )
            ),
        )
    )
    assert bad_draft.status == "failed"
    assert "missing_sender_email" in bad_draft.errors


def test_email_approval_auto_smtp_send_and_linkedin_agent(tmp_path: Path, monkeypatch: Any) -> None:
    from uuid import UUID
    from app.api.v1 import core_routes
    from app.api.v1.core_routes import ApprovalDecisionRequest, decide_approval_endpoint
    from app.config import get_settings

    monkeypatch.setenv("AWF_EMAIL_ADDRESS", "")
    monkeypatch.setenv("AWF_EMAIL_APP_PASSWORD", "")
    monkeypatch.setenv("AWF_LINKEDIN_ACCESS_TOKEN", "")
    monkeypatch.setenv("AWF_LINKEDIN_AUTHOR_URN", "")
    get_settings.cache_clear()

    db = _setup_db(tmp_path)
    reg = register(AuthRequest(email="owner@test.local", password="OwnerPassword123!"), db)
    claims = {"sub": reg["id"], "role": "owner"}
    llm = FakeLlm()

    # 1. Draft email reply -> creates pending approval, then approving dispatches SMTP send
    sent_calls: list[dict[str, Any]] = []

    def fake_smtp(settings: Any, to_email: str, subject: str, body: str, in_reply_to: str = "") -> dict[str, Any]:
        sent_calls.append({"to": to_email, "subject": subject, "body": body})
        return {"sent": True, "to": to_email, "subject": subject}

    monkeypatch.setattr(core_routes, "send_smtp_email", fake_smtp)

    from app.agents.email_agent import EmailAgent

    t_mail = Task(department_key="email", agent_id="dept_email", description="Reply to client")
    db.add(t_mail)
    db.flush()
    mail_res = _run_coro(
        EmailAgent(llm=llm).execute(
            db,
            TaskAssignment(
                envelope=TaskEnvelope(
                    task_id=t_mail.id,
                    department="email",
                    assigned_agent_id="dept_email",
                    description="Reply to client",
                    inputs={"sender": "buyer@acme.com", "subject": "Pricing"},
                )
            ),
        )
    )
    assert mail_res.status == "needs_approval"
    appr_id = UUID(mail_res.output["approval_id"])
    decision_res = _run_coro(
        decide_approval_endpoint(appr_id, ApprovalDecisionRequest(decision="approved"), claims=claims, db=db)
    )
    assert decision_res["status"] == "approved"
    assert decision_res["dispatched"] is True
    assert len(sent_calls) == 1 and sent_calls[0]["to"] == "buyer@acme.com"

    # 2. LinkedIn agent handles trend queries (including ResearchReport context) and approval-gated post drafting
    db.add(ResearchReport(task_id=t_mail.id, title="AI Agentic Workflows 2026", summary="Multi-agent orchestration is trending."))
    db.flush()
    res_trends = _run_coro(
        chat_with_manager(
            ChatRequest(message="LinkedIn par new tech trends aur analytics batao"), claims=claims, db=db, llm=llm
        )
    )
    assert res_trends["department"] == "linkedin"
    assert res_trends["status"] == "completed"

    res_post = _run_coro(
        chat_with_manager(
            ChatRequest(message="AI Agents 2026 par LinkedIn post likho"), claims=claims, db=db, llm=llm
        )
    )
    assert res_post["department"] == "linkedin"
    assert res_post["status"] == "waiting_approval"
    assert db.query(LinkedInPost).filter_by(status="pending_approval").count() == 1
    assert db.query(Approval).filter_by(action_type="publish_linkedin_post", status="pending").count() == 1


def test_internal_n8n_scheduled_endpoints(tmp_path: Path, monkeypatch: Any) -> None:
    import pytest
    from fastapi import HTTPException
    from app.api.v1.core_routes import (
        InternalDispatchRequest,
        InternalNotifyRequest,
        LinkedInDraftTriggerRequest,
        _require_n8n_internal_token,
        internal_n8n_dispatch_task,
        internal_n8n_email_sync,
        internal_n8n_linkedin_draft,
        internal_n8n_notify,
    )
    from app.config import get_settings

    monkeypatch.setenv("AWF_N8N_INTERNAL_TOKEN", "test-internal-secret-token")
    monkeypatch.setenv("AWF_EMAIL_ADDRESS", "")
    monkeypatch.setenv("AWF_EMAIL_APP_PASSWORD", "")
    monkeypatch.setenv("AWF_LINKEDIN_ACCESS_TOKEN", "")
    monkeypatch.setenv("AWF_LINKEDIN_AUTHOR_URN", "")
    get_settings.cache_clear()

    with pytest.raises(HTTPException):
        _require_n8n_internal_token("wrong-token")
    _require_n8n_internal_token("test-internal-secret-token")

    db = _setup_db(tmp_path)
    llm = FakeLlm()

    eml_res = internal_n8n_email_sync(_=None, db=db)
    assert eml_res["workflow_id"] == "WF-EML-01"
    assert eml_res["status"] == "completed"

    li_res = _run_coro(
        internal_n8n_linkedin_draft(
            LinkedInDraftTriggerRequest(topic="Local Ollama Agents"),
            _=None,
            db=db,
            llm=llm,
        )
    )
    assert li_res["workflow_id"] == "WF-LI-01"
    assert li_res["status"] == "waiting_approval"

    disp_res = _run_coro(
        internal_n8n_dispatch_task(
            InternalDispatchRequest(description="Company status report", department="reporting"),
            _=None,
            db=db,
            llm=llm,
        )
    )
    assert disp_res["workflow_id"] == "WF-MGR-02"
    assert disp_res["department"] == "reporting"
    assert disp_res["status"] == "completed"

    notif_res = internal_n8n_notify(
        InternalNotifyRequest(event_type="tech_trend", source="WF-LI-01", entity_id="e1", summary="Ready"),
        _=None,
        db=db,
    )
    assert notif_res["status"] in ("notified", "logged_low_priority", "recorded")
