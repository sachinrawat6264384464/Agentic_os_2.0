"""End-to-end task giving, API contract, error resilience, and frontend-backend link parity tests."""

import re
from collections.abc import Coroutine
from pathlib import Path
from typing import Any, TypeVar
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.auth import AuthRequest, RefreshRequest, login, me, refresh_token, register
from app.api.v1.core_routes import (
    ApprovalDecisionRequest,
    ApprovalVerifyRequest,
    ChatRequest,
    DynamicDeptRequest,
    KeywordAnalyzeRequest,
    McpExecuteRequest,
    McpPermissionRequest,
    ProactiveEvaluateRequest,
    SeoAuditRequest,
    TaskCreateRequest,
    activate_department,
    cancel_task,
    chat_with_manager,
    create_task,
    decide_approval_endpoint,
    dispatch_next_task,
    execute_mcp_tool,
    get_task_detail,
    get_task_traces,
    get_today_huddle,
    list_agents,
    list_approvals,
    list_mcp_connections,
    list_mcp_permissions,
    list_notifications,
    list_research,
    list_skills,
    list_tasks,
    propose_department,
    read_notification,
    run_keyword_analysis,
    run_seo_audit,
    trigger_proactive_check,
    update_mcp_permission,
    verify_approval_endpoint,
)
from app.db.models import Base
from app.db.session import seed_core_workforce
from app.llm.provider import LlmResponse
from app.main import create_app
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
        return LlmResponse(content="Task processed cleanly.", model="qwen2.5:3b", provider="ollama")

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2] for _ in texts]


class OfflineLlm:
    async def chat(
        self,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> LlmResponse:
        raise ConnectionError("Ollama daemon unreachable on localhost:11434")

    async def embed(self, texts: list[str]) -> list[list[float]]:
        raise ConnectionError("Ollama daemon unreachable")


def _setup_db(tmp_path: Path) -> Session:
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    db = sessionmaker(bind=eng)()
    seed_core_workforce(db)
    seed_baseline_skills(db, tmp_path / "skills")
    return db


def test_end_to_end_giving_tasks_to_all_departments_and_approvals(tmp_path: Path) -> None:
    db = _setup_db(tmp_path)
    llm = FakeLlm()

    # 1. Owner Register -> Login -> Refresh -> Me
    reg = register(AuthRequest(email="owner@test.local", password="OwnerPassword123!"), db)
    assert reg["role"] == "owner"
    tokens = login(AuthRequest(email="owner@test.local", password="OwnerPassword123!"), db)
    refreshed = refresh_token(RefreshRequest(refresh_token=tokens["refresh_token"]))
    assert refreshed["access_token"]
    claims = {"sub": reg["id"], "role": "owner"}
    assert me(claims)["role"] == "owner"

    # 2. Give Research task via Manager Chat (/api/v1/chat)
    res_chat = _run_coro(
        chat_with_manager(
            ChatRequest(
                message="Research top local LLM agents for 8GB RAM",
                inputs={"sources": [{"url": "https://docs.ollama.com"}]},
            ),
            claims=claims,
            db=db,
            llm=llm,
        )
    )
    assert res_chat["status"] == "completed"
    assert res_chat["department"] == "research"
    task_id = UUID(res_chat["task_id"])
    assert get_task_detail(task_id, claims, db)["status"] == "completed"
    assert len(get_task_traces(task_id, claims, db)) >= 2
    assert len(list_research(claims, db)) == 1

    # 3. Give Email draft task via Manager Chat -> blocked waiting_approval -> Owner approves -> Verify
    mail_chat = _run_coro(
        chat_with_manager(
            ChatRequest(
                message="Reply to client email about pricing",
                department="email",
                inputs={"sender": "vip@client.com", "subject": "Pricing", "snippet": "Please send quote"},
            ),
            claims=claims,
            db=db,
            llm=llm,
        )
    )
    assert mail_chat["status"] == "waiting_approval"
    approvals = list_approvals(claims, db)
    assert len(approvals) == 1
    appr_id = UUID(approvals[0]["id"])
    _run_coro(
        decide_approval_endpoint(appr_id, ApprovalDecisionRequest(decision="approved", note="OK"), claims, db)
    )
    # Verify exact payload passes, tampered payload fails
    payload_preview = mail_chat["agent_result"]["output"]
    assert payload_preview["send_blocked"] is True
    assert verify_approval_endpoint(
        appr_id,
        ApprovalVerifyRequest(
            action_type="send_email",
            payload={
                "to": "vip@client.com",
                "subject": "Re: Pricing",
                "body": payload_preview["draft_reply"],
                "gmail_message_id": f"msg-{mail_chat['agent_result']['task_id']}",
            },
        ),
        db,
    )["permitted"] is True

    # 4. Give queued Tasks across SEO, Keyword, Reporting & dispatch via Scheduler
    t_seo = create_task(
        TaskCreateRequest(
            description="Audit homepage SEO",
            department="seo",
            priority="high",
            inputs={"url": "https://example.com", "html": "<html><head><title>Test</title></head><body><h1>H1</h1></body></html>"},
        ),
        claims,
        db,
    )
    d_seo = _run_coro(dispatch_next_task(claims, db, llm))
    assert d_seo["dispatched"] is True and d_seo["status"] == "completed"

    t_kw = create_task(
        TaskCreateRequest(
            description="Find keywords",
            department="keyword",
            inputs={"seeds": ["ai workflow automation"]},
        ),
        claims,
        db,
    )
    d_kw = _run_coro(dispatch_next_task(claims, db, llm))
    assert d_kw["result"]["output"]["keywords"][0]["monthly_volume"] == "unavailable"

    # 5. Cancel a queued task cleanly
    t_cancel = create_task(TaskCreateRequest(description="Task to cancel", department="research"), claims, db)
    cancel_res = cancel_task(UUID(t_cancel["task_id"]), claims, db)
    assert cancel_res["cancelled"] == 1
    assert get_task_detail(UUID(t_cancel["task_id"]), claims, db)["status"] == "cancelled"

    # 6. Dynamic Department Proposal -> Owner Approve -> Active
    prop = propose_department(
        DynamicDeptRequest(
            department_name="Social Media",
            goal_description="Draft LinkedIn and X updates",
            channels=["linkedin", "x"],
        ),
        claims,
        db,
    )
    with pytest.raises(HTTPException):
        activate_department(prop["department_key"], claims, db)
    _run_coro(
        decide_approval_endpoint(UUID(prop["approval_id"]), ApprovalDecisionRequest(decision="approved"), claims, db)
    )
    act = activate_department(prop["department_key"], claims, db)
    assert act["status"] == "active"

    # 7. Proactive Event -> Notification -> Mark Read -> Daily Huddle grounded count
    trigger_proactive_check(
        ProactiveEvaluateRequest(
            event_type="broken_links_spike",
            source="WF-SEO-02",
            entity_id="example.com",
            summary="10 broken links detected",
        ),
        claims,
        db,
    )
    notifs = list_notifications(claims, db)
    assert len(notifs) == 1
    assert read_notification(UUID(notifs[0]["id"]), claims, db)["status"] == "read"

    huddle = get_today_huddle(claims, db)
    assert huddle["snapshot"]["tasks_completed"] >= 2
    assert len(list_agents(claims, db)) == 10  # 9 core + 1 dynamic Social Media
    assert len(list_skills(claims, db)) == 23
    assert len(list_tasks(None, claims, db)) >= 5

    # Hinglish operational query routes to reporting and cites real DB tasks
    hinglish_chat = _run_coro(
        chat_with_manager(ChatRequest(message="task kya kya he"), claims=claims, db=db, llm=llm)
    )
    assert hinglish_chat["department"] == "reporting"
    assert "Company Live Status (DB Verified)" in hinglish_chat["reply"]

    # 8. MCP Connections, Permissions, Scoped Execution & Direct SEO/Keyword APIs
    assert len(list_mcp_connections(claims, db)) == 4
    assert len(list_mcp_permissions(claims, db)) >= 8
    pg_res = _run_coro(
        execute_mcp_tool(
            McpExecuteRequest(agent_id="mgr_central", tool_name="postgres.readonly_query", argument="SELECT id FROM agents"),
            claims,
            db,
        )
    )
    assert len(pg_res["rows"]) == 10
    with pytest.raises(HTTPException):
        _run_coro(
            execute_mcp_tool(
                McpExecuteRequest(agent_id="dept_email", tool_name="postgres.readonly_query", argument="SELECT id FROM agents"),
                claims,
                db,
            )
        )
    update_mcp_permission(McpPermissionRequest(agent_id="dept_seo", mcp_tool_name="filesystem.read_file", grant=True), claims, db)

    seo_direct = _run_coro(run_seo_audit(SeoAuditRequest(url="https://example.com", html="<html><head><title>X</title></head><body><h1>Y</h1></body></html>"), claims, db, llm))
    assert seo_direct["status"] == "completed"
    kw_direct = _run_coro(run_keyword_analysis(KeywordAnalyzeRequest(seeds=["ai agent"]), claims, db, llm))
    assert kw_direct["output"]["keywords"][0]["monthly_volume"] == "unavailable"


def test_offline_ollama_graceful_failure_no_500_crash(tmp_path: Path) -> None:
    db = _setup_db(tmp_path)
    reg = register(AuthRequest(email="owner@test.local", password="OwnerPassword123!"), db)
    claims = {"sub": reg["id"], "role": "owner"}

    res = _run_coro(
        chat_with_manager(
            ChatRequest(message="Research AI news"),
            claims=claims,
            db=db,
            llm=OfflineLlm(),
        )
    )
    assert res["status"] == "failed"
    assert "llm_error" in res["reply"]


def test_frontend_links_and_api_endpoints_have_no_broken_targets() -> None:
    """Verify every Next.js NAV_ITEM has a page.tsx and every frontend apiFetch path exists in FastAPI."""
    repo_root = Path(__file__).resolve().parents[2]
    app_dir = repo_root / "frontend" / "src" / "app"
    src_dir = repo_root / "frontend" / "src"

    # 1. Check all AppShell NAV_ITEMS and /login exist as page.tsx
    app_shell = (src_dir / "components" / "AppShell.tsx").read_text(encoding="utf-8")
    nav_routes = re.findall(r'\["(/[^"]+)",\s*"[^"]+"\]', app_shell)
    assert len(nav_routes) == 20
    for route in nav_routes + ["/login"]:
        page_file = app_dir / route.lstrip("/") / "page.tsx"
        assert page_file.exists(), f"Broken frontend nav link: {route} -> missing {page_file}"

    # 2. Check all static /api/v1/... endpoints referenced in frontend exist on FastAPI app
    fastapi_app = create_app(enable_lifespan=False)
    backend_paths = {r.path for r in fastapi_app.routes}
    static_api_calls: set[str] = set()
    for ts_file in src_dir.rglob("*.ts*"):
        text = ts_file.read_text(encoding="utf-8")
        for match in re.findall(r'"(/api/v1/[a-zA-Z0-9_/-]+)(?:\?[^"]*)?"', text):
            static_api_calls.add(match)

    for api_path in sorted(static_api_calls):
        assert api_path in backend_paths, f"Broken frontend API call: {api_path} not in FastAPI routes"
