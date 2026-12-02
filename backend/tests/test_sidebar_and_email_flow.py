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
    list_mcp_connections,
    list_mcp_permissions,
    list_notifications,
    list_research,
    list_skills,
    list_tasks,
    list_whatsapp,
    list_workflow_runs,
    llm_usage_summary,
)
from app.contracts.messages import TaskAssignment, TaskEnvelope
from app.db.models import Base, EmailRecord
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
    assert isinstance(list_whatsapp(claims, db), list)
    assert isinstance(list_research(claims, db), list)
    assert isinstance(list_notifications(claims, db), list)
    assert isinstance(list_audit_logs(claims, db), list)
    assert isinstance(llm_usage_summary(claims, db), list)


def test_email_latest_inbox_query_and_no_fabrication(tmp_path: Path) -> None:
    db = _setup_db(tmp_path)
    reg = register(AuthRequest(email="owner@test.local", password="OwnerPassword123!"), db)
    claims = {"sub": reg["id"], "role": "owner"}
    llm = FakeLlm()

    # When 0 emails exist in DB, Manager gives honest status (no fabricated emails)
    res_empty = _run_coro(
        chat_with_manager(ChatRequest(message="mere latest email kya hai"), claims=claims, db=db, llm=llm)
    )
    assert res_empty["department"] == "email"
    assert res_empty["status"] == "completed"
    assert "0 synced emails" in res_empty["reply"]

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
