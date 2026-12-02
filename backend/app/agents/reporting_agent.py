"""Reporting Agent (dept_reporting) — grounded exclusively in real database execution records."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.agents.base import BaseDepartmentAgent
from app.contracts.messages import AgentResult, TaskAssignment
from app.db.models import Approval, EmailRecord, ResearchReport, Task, WhatsAppMessage


def compute_grounded_metrics(db: Session, since_hours: int = 24) -> dict[str, Any]:
    """Deterministic SQL aggregation across all operational tables (zero LLM fabrication)."""
    cutoff = datetime.now(UTC) - timedelta(hours=since_hours)
    completed = db.query(Task).filter(Task.status == "completed", Task.completed_at >= cutoff).count()
    pending = db.query(Task).filter(Task.status.in_(["queued", "planning", "running"])).count()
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
    return {
        "window_hours": since_hours,
        "tasks_completed": completed,
        "tasks_pending": pending,
        "tasks_failed": failed,
        "pending_approvals": pending_approvals,
        "important_emails": important_emails,
        "important_whatsapp": important_wa,
        "research_reports": research_count,
        "keyword_opportunities": "unavailable",
    }


class ReportingAgent(BaseDepartmentAgent):
    agent_id = "dept_reporting"
    department = "reporting"

    async def execute(self, db: Session, assignment: TaskAssignment) -> AgentResult:
        env = assignment.envelope
        metrics = compute_grounded_metrics(db)
        return AgentResult(
            task_id=env.task_id,
            agent_id=self.agent_id,
            status="completed",
            output={"snapshot": metrics},
            metrics=metrics,
        )
