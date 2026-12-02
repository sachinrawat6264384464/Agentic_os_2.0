"""Scheduler worker runner connecting SchedulerJob queue to Manager & Department Agents."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.agents.registry import resolve_agent
from app.contracts.messages import TaskAssignment, TaskEnvelope
from app.db.models import Task
from app.llm.provider import LlmClientProtocol, OllamaLlmClient
from app.manager.graph import ManagerGraphRunner
from app.scheduler.manager import fetch_next_ready_job


async def dispatch_next_job(
    db: Session,
    worker_id: str = "local-worker-1",
    llm: LlmClientProtocol | None = None,
) -> dict[str, Any]:
    """Dequeue and execute the highest-priority ready SchedulerJob."""
    job = fetch_next_ready_job(db, worker_id=worker_id)
    if job is None:
        return {"dispatched": False, "reason": "no_ready_jobs"}

    task = db.get(Task, job.task_id)
    if task is None:
        job.status = "failed"
        db.commit()
        return {"dispatched": False, "reason": "task_not_found"}

    client = llm or OllamaLlmClient()
    if task.agent_id == "mgr_central":
        state = await ManagerGraphRunner(llm=client).run(db, task, task.description)
        job.status = "completed" if state.status in ("completed", "waiting_approval") else "failed"
        job.locked_until = None
        db.commit()
        return {
            "dispatched": True,
            "job_id": str(job.id),
            "task_id": str(task.id),
            "status": state.status,
            "report": state.final_report,
        }

    agent = resolve_agent(db, task.department_key, llm=client)
    if agent is None:
        task.status = "failed"
        task.result = {"errors": [f"no_active_agent_for_department:{task.department_key}"]}
        job.status = "failed"
        job.locked_until = None
        db.commit()
        return {"dispatched": True, "job_id": str(job.id), "task_id": str(task.id), "status": "failed"}

    task.status = "running"
    task.started_at = datetime.now(UTC)
    db.flush()

    envelope = TaskEnvelope(
        task_id=task.id,
        parent_id=task.parent_id,
        correlation_id=task.correlation_id,
        department=task.department_key,
        assigned_agent_id=agent.agent_id,
        description=task.description,
        priority=task.priority,  # type: ignore[arg-type]
        inputs=dict(task.inputs or {}),
    )
    result = await agent.execute(db, TaskAssignment(envelope=envelope))
    task.status = "waiting_approval" if result.status == "needs_approval" else result.status
    task.result = result.model_dump(mode="json")
    if result.status in ("completed", "failed"):
        task.completed_at = datetime.now(UTC)
    job.status = "completed" if result.status in ("completed", "needs_approval") else "failed"
    job.locked_until = None
    db.commit()
    return {
        "dispatched": True,
        "job_id": str(job.id),
        "task_id": str(task.id),
        "status": task.status,
        "result": task.result,
    }
