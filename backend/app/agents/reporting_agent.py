"""Reporting Agent (dept_reporting) — grounded exclusively in real database execution records."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.agents.base import BaseDepartmentAgent, LlmExecutionError
from app.contracts.messages import AgentResult, TaskAssignment
from app.db.models import Agent, Approval, EmailRecord, ResearchReport, Skill, Task, WhatsAppMessage


def compute_grounded_metrics(db: Session, since_hours: int = 24) -> dict[str, Any]:
    """Deterministic SQL aggregation across all operational tables (zero LLM fabrication)."""
    cutoff = datetime.now(UTC) - timedelta(hours=since_hours)
    completed = db.query(Task).filter(Task.status == "completed", Task.completed_at >= cutoff).count()
    pending = db.query(Task).filter(Task.status.in_(["queued", "planning", "running"])).count()
    waiting_approval = db.query(Task).filter(Task.status == "waiting_approval").count()
    failed = db.query(Task).filter(Task.status == "failed", Task.created_at >= cutoff).count()
    pending_approvals = db.query(Approval).filter(Approval.status == "pending").count()
    important_emails = (
        db.query(EmailRecord)
        .filter(EmailRecord.priority.in_(["high", "urgent"]), EmailRecord.received_at >= cutoff)
        .count()
    )
    important_wa = (
        db.query(WhatsAppMessage)
        .filter(WhatsAppMessage.priority.in_(["high", "urgent"]), WhatsAppMessage.received_at >= cutoff)
        .count()
    )
    research_count = db.query(ResearchReport).filter(ResearchReport.created_at >= cutoff).count()
    active_agents = db.query(Agent).filter(Agent.status == "active").count()
    enabled_skills = db.query(Skill).filter(Skill.status == "enabled").count()
    return {
        "window_hours": since_hours,
        "tasks_completed": completed,
        "tasks_pending": pending,
        "tasks_waiting_approval": waiting_approval,
        "tasks_failed": failed,
        "pending_approvals": pending_approvals,
        "important_emails": important_emails,
        "important_whatsapp": important_wa,
        "research_reports": research_count,
        "active_agents": active_agents,
        "enabled_skills": enabled_skills,
        "keyword_opportunities": "unavailable",
    }


def build_grounded_company_brief(db: Session, exclude_task_ids: set[Any] | None = None) -> dict[str, Any]:
    """Fetch real tasks, active agents, and pending approvals from PostgreSQL."""
    exclude = exclude_task_ids or set()
    metrics = compute_grounded_metrics(db)

    recent_tasks_rows = db.query(Task).order_by(Task.created_at.desc()).limit(15).all()
    tasks_list = [
        {
            "id": str(t.id),
            "department": t.department_key,
            "description": t.description[:120],
            "status": t.status,
            "priority": t.priority,
        }
        for t in recent_tasks_rows
        if t.id not in exclude and t.parent_id not in exclude
    ][:10]

    agents_list = [
        {"id": a.id, "department": a.department_key, "role": a.role, "status": a.status}
        for a in db.query(Agent).order_by(Agent.id.asc()).all()
    ]
    approvals_list = [
        {"id": str(a.id), "action_type": a.action_type, "summary": a.summary}
        for a in db.query(Approval).filter_by(status="pending").limit(10).all()
    ]

    lines = [
        f"Company Live Status (DB Verified): Completed={metrics['tasks_completed']}, "
        f"Pending={metrics['tasks_pending']}, Waiting Approval={metrics['tasks_waiting_approval']}, "
        f"Failed={metrics['tasks_failed']}, Active Agents={metrics['active_agents']}, "
        f"Enabled Skills={metrics['enabled_skills']}."
    ]
    if tasks_list:
        lines.append("Recent Tasks:")
        for item in tasks_list:
            lines.append(f"- [{item['status']}] ({item['department']}) {item['description']}")
    else:
        lines.append("Recent Tasks: Abhi tak koi aur task queue/complete nahi hua hai.")

    if approvals_list:
        lines.append("Pending Approvals:")
        for ap in approvals_list:
            lines.append(f"- [{ap['action_type']}] {ap['summary']}")

    return {
        "snapshot": metrics,
        "tasks": tasks_list,
        "agents": agents_list,
        "pending_approvals": approvals_list,
        "formatted_reply": "\n".join(lines),
    }


class ReportingAgent(BaseDepartmentAgent):
    agent_id = "dept_reporting"
    department = "reporting"

    async def execute(self, db: Session, assignment: TaskAssignment) -> AgentResult:
        env = assignment.envelope
        exclude_ids = {env.task_id}
        if env.parent_id:
            exclude_ids.add(env.parent_id)

        brief = build_grounded_company_brief(db, exclude_task_ids=exclude_ids)
        try:
            resp = await self.safe_llm_chat(
                db,
                env.task_id,
                [
                    {
                        "role": "system",
                        "content": (
                            "You are the Reporting Agent of Agentic_os 2.0. Answer the Owner's question directly "
                            "in simple Hinglish or English using ONLY the verified database facts below. "
                            "Do NOT translate the Owner's question or explain Hindi grammar."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Owner asked: {env.description}\n\nVerified DB Facts:\n{brief['formatted_reply']}",
                    },
                ],
            )
            llm_summary = resp.content.strip()
        except LlmExecutionError:
            llm_summary = ""

        # Always include verified DB facts alongside concise summary so small models never drop numbers
        combined_reply = (
            f"{brief['formatted_reply']}\n\nSummary: {llm_summary}"
            if llm_summary
            else brief["formatted_reply"]
        )
        return AgentResult(
            task_id=env.task_id,
            agent_id=self.agent_id,
            status="completed",
            output={**brief, "summary": combined_reply},
            metrics=brief["snapshot"],
        )
