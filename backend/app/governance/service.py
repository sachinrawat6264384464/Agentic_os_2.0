"""Governance, Approvals, Kill Switch, and Emergency Stop (P1 & P11)."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models import Agent, Approval, ApprovalHistory, AuditLog, SchedulerJob, Task


def decide_approval(
    db: Session,
    approval_id: UUID,
    decision: str,
    actor_id: UUID | None = None,
    note: str = "",
) -> Approval:
    """Approve or reject an ApprovalRequest and append immutable history + audit records."""
    if decision not in ("approved", "rejected"):
        raise ValueError("Decision must be 'approved' or 'rejected'")
    appr = db.get(Approval, approval_id)
    if appr is None:
        raise ValueError("Approval not found")
    prev = appr.status
    appr.status = decision
    appr.decided_at = datetime.now(UTC)
    appr.decided_by = actor_id
    db.add(
        ApprovalHistory(
            approval_id=appr.id,
            previous_status=prev,
            new_status=decision,
            actor_id=actor_id,
            note=note,
        )
    )
    db.add(
        AuditLog(
            actor_id=str(actor_id or "owner"),
            action=f"approval.{decision}",
            target_type="approval",
            target_id=str(appr.id),
            details={"action_type": appr.action_type, "note": note},
        )
    )
    db.commit()
    return appr


def emergency_stop_all(db: Session, actor_id: str = "owner") -> dict[str, int]:
    """Global kill switch: pause all non-manager agents and cancel active tasks/jobs."""
    paused_agents = 0
    for ag in db.query(Agent).filter(Agent.status == "active").all():
        ag.status = "paused"
        paused_agents += 1

    cancelled_tasks = 0
    for t in db.query(Task).filter(Task.status.in_(["queued", "planning", "running", "waiting_approval"])).all():
        t.cancel_requested = True
        t.status = "cancelled"
        t.completed_at = datetime.now(UTC)
        cancelled_tasks += 1

    for j in db.query(SchedulerJob).filter(SchedulerJob.status.in_(["queued", "running"])).all():
        j.status = "cancelled"

    db.add(
        AuditLog(
            actor_id=actor_id,
            action="governance.emergency_stop",
            target_type="system",
            target_id="all",
            details={"paused_agents": paused_agents, "cancelled_tasks": cancelled_tasks},
        )
    )
    db.commit()
    return {"paused_agents": paused_agents, "cancelled_tasks": cancelled_tasks}


def set_agent_status(db: Session, agent_id: str, new_status: str, actor_id: str = "owner") -> Agent | None:
    if new_status not in ("active", "paused", "retired"):
        raise ValueError("Invalid agent status")
    ag = db.get(Agent, agent_id)
    if ag is None:
        return None
    prev = ag.status
    ag.status = new_status
    db.add(
        AuditLog(
            actor_id=actor_id,
            action="governance.agent_status_change",
            target_type="agent",
            target_id=agent_id,
            details={"from": prev, "to": new_status},
        )
    )
    db.commit()
    return ag
