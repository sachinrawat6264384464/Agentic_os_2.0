"""Manager Loop, 9 Core Agents, Anti-Fabrication, Approval Gates & Loop Guards Tests."""

from collections.abc import Coroutine
from pathlib import Path
from typing import Any, TypeVar

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.agents.registry import resolve_agent
from app.contracts.messages import TaskAssignment, TaskEnvelope
from app.db.models import Approval, Base, Task
from app.db.session import seed_core_workforce
from app.llm.provider import LlmResponse
from app.manager.graph import ManagerGraphRunner
from app.skills.registry import seed_baseline_skills

T = TypeVar("T")


def _run_coro(coro: Coroutine[Any, Any, T]) -> T:
    """Drive pure-async coroutines cleanly without opening OS loopback sockets."""
    try:
        coro.send(None)
    except StopIteration as stop:
        return stop.value  # type: ignore[return-value]
    raise RuntimeError("Coroutine yielded unexpectedly in synchronous test")


class FakeLlmClient:
    async def chat(
        self,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> LlmResponse:
        return LlmResponse(
            content="Verified concise summary from fake Ollama.",
            model="qwen2.5:3b",
            provider="ollama",
            tokens_in=40,
            tokens_out=15,
            duration_ms=12,
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2, 0.3] for _ in texts]


def _make_db() -> Session:
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    db = sessionmaker(bind=eng)()
    seed_core_workforce(db)
    return db


def test_seed_9_core_agents_and_23_skills(tmp_path: Path) -> None:
    db = _make_db()
    created = seed_baseline_skills(db, tmp_path / "skills")
    assert created == 23
    for dept in ("research", "seo", "keyword", "email", "linkedin", "development", "business", "reporting"):
        assert resolve_agent(db, dept, llm=FakeLlmClient()) is not None


def test_manager_research_e2e_and_loop_guards() -> None:
    db = _make_db()
    task = Task(
        department_key="management",
        agent_id="mgr_central",
        description="Research local LLM frameworks",
        inputs={"sources": [{"url": "https://langchain-ai.github.io/langgraph/"}]},
    )
    db.add(task)
    db.commit()

    runner = ManagerGraphRunner(llm=FakeLlmClient())
    state = _run_coro(runner.run(db, task, task.description))
    assert state.status == "completed"
    assert state.target_department == "research"
    assert "Verified concise summary" in state.final_report

    assert runner.validate_handoff(["mgr_central", "dept_research"], "dept_research", 2) is False
    assert runner.validate_handoff(["mgr_central"], "dept_seo", 4) is False
    assert runner.validate_handoff(["mgr_central"], "dept_seo", 2) is True


def test_seo_keyword_email_linkedin_dev_reporting_contracts() -> None:
    db = _make_db()
    llm = FakeLlmClient()

    # SEO agent respects robots.txt and parses HTML + JSON-LD
    seo = resolve_agent(db, "seo", llm=llm)
    assert seo is not None
    blocked_res = _run_coro(
        seo.execute(
            db,
            TaskAssignment(
                envelope=TaskEnvelope(
                    department="seo",
                    assigned_agent_id="dept_seo",
                    description="Audit",
                    inputs={"url": "https://example.com/private", "robots_txt": "User-agent: *\nDisallow: /private"},
                )
            ),
        )
    )
    assert blocked_res.status == "failed"

    ok_seo = _run_coro(
        seo.execute(
            db,
            TaskAssignment(
                envelope=TaskEnvelope(
                    department="seo",
                    assigned_agent_id="dept_seo",
                    description="Audit",
                    inputs={
                        "url": "https://example.com/",
                        "html": "<html><head><title>Hi</title><script type='application/ld+json'>{}</script></head><body><h1>Main</h1></body></html>",
                    },
                )
            ),
        )
    )
    assert ok_seo.output["audit"]["geo_aeo_ready"] is True

    # Keyword agent never fabricates volumes
    kw = resolve_agent(db, "keyword", llm=llm)
    assert kw is not None
    kw_res = _run_coro(
        kw.execute(
            db,
            TaskAssignment(
                envelope=TaskEnvelope(
                    department="keyword",
                    assigned_agent_id="dept_keyword",
                    description="Keywords",
                    inputs={"seeds": ["best seo tool", "buy ai agent"]},
                )
            ),
        )
    )
    assert all(r["monthly_volume"] == "unavailable" for r in kw_res.output["keywords"])

    # Email & WhatsApp require Owner approval before sending
    email_ag = resolve_agent(db, "email", llm=llm)
    assert email_ag is not None
    t_mail = Task(department_key="email", agent_id="dept_email", description="Draft reply")
    db.add(t_mail)
    db.flush()
    mail_res = _run_coro(
        email_ag.execute(
            db,
            TaskAssignment(
                envelope=TaskEnvelope(
                    task_id=t_mail.id,
                    department="email",
                    assigned_agent_id="dept_email",
                    description="Draft reply",
                    inputs={"sender": "client@acme.com", "subject": "Quote", "snippet": "Need quote"},
                )
            ),
        )
    )
    assert mail_res.status == "needs_approval"
    assert mail_res.output["send_blocked"] is True
    assert db.query(Approval).filter_by(action_type="send_email", status="pending").count() == 1

    # Dev agent refuses merge/deploy
    dev_ag = resolve_agent(db, "development", llm=llm)
    assert dev_ag is not None
    dev_res = _run_coro(
        dev_ag.execute(
            db,
            TaskAssignment(
                envelope=TaskEnvelope(
                    department="development",
                    assigned_agent_id="dept_dev",
                    description="Please merge PR #12 and deploy to prod",
                )
            ),
        )
    )
    assert dev_res.status == "failed"
