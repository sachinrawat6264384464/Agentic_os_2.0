"""Centralized Task Scheduler & Resource Manager (Doc 22) tuned for 8 GB RAM."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.security import canonical_payload_hash
from app.db.models import SchedulerJob, Task, TaskDependency

PRIORITY_WEIGHTS = {"urgent": 100, "high": 75, "normal": 50, "low": 25, "background": 10}


def schedule_task_job(
    db: Session,
    task: Task,
    defer_seconds: int = 0,
    schedule_id: UUID | None = None,
) -> SchedulerJob:
    """Create a deduplicated scheduler job for a Task."""
    bucket = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M")
    dedupe_key = canonical_payload_hash(
        {"agent": task.agent_id, "desc": task.description.strip().lower(), "bucket": bucket}
    )[:64]
    existing = db.query(SchedulerJob).filter_by(dedupe_key=dedupe_key).first()
    if existing is not None:
        return existing

    job = SchedulerJob(
        schedule_id=schedule_id,
        task_id=task.id,
        dedupe_key=dedupe_key,
        priority_weight=PRIORITY_WEIGHTS.get(task.priority, 50),
        status="queued",
        run_at=datetime.now(UTC) + timedelta(seconds=defer_seconds),
    )
    db.add(job)
    db.commit()
    return job


def are_dependencies_satisfied(db: Session, task_id: UUID) -> bool:
    """Return True iff every upstream dependency task is completed."""
    deps = db.query(TaskDependency).filter_by(task_id=task_id).all()
    for dep in deps:
        upstream = db.get(Task, dep.depends_on_id)
        if upstream is None or upstream.status != "completed":
            return False
    return True


def fetch_next_ready_job(db: Session, worker_id: str, lock_ttl_s: int = 300) -> SchedulerJob | None:
    """Fetch highest-priority due job whose dependencies are satisfied and lock it."""
    now = datetime.now(UTC)
    candidates = (
        db.query(SchedulerJob)
        .filter(SchedulerJob.status == "queued", SchedulerJob.run_at <= now)
        .order_by(SchedulerJob.priority_weight.desc(), SchedulerJob.run_at.asc())
        .all()
    )
    for job in candidates:
        task = db.get(Task, job.task_id)
        if task is None or task.cancel_requested or task.status == "cancelled":
            job.status = "cancelled"
            db.flush()
            continue
        if not are_dependencies_satisfied(db, job.task_id):
            continue
        job.status = "running"
        job.locked_until = now + timedelta(seconds=lock_ttl_s)
        db.commit()
        return job
    db.commit()
    return None


def recover_stalled_jobs(db: Session, max_retries: int = 3) -> dict[str, int]:
    """Recover crashed/expired jobs on startup or periodic sweep."""
    now = datetime.now(UTC)
    stalled = (
        db.query(SchedulerJob)
        .filter(SchedulerJob.status == "running", SchedulerJob.locked_until < now)
        .all()
    )
    requeued = 0
    failed = 0
    for job in stalled:
        task = db.get(Task, job.task_id)
        if job.retry_count < max_retries:
            job.retry_count += 1
            job.status = "queued"
            job.locked_until = None
            job.run_at = now + timedelta(seconds=15 * job.retry_count)
            if task:
                task.retry_count = job.retry_count
                task.status = "queued"
            requeued += 1
        else:
            job.status = "failed"
            if task:
                task.status = "failed"
            failed += 1
    db.commit()
    return {"requeued": requeued, "failed": failed}


def cancel_task_tree(db: Session, task_id: UUID) -> dict[str, Any]:
    """Mark task, children, and scheduler jobs as cancelled."""
    task = db.get(Task, task_id)
    if task is None:
        return {"found": False, "cancelled": 0}
    to_cancel = [task] + db.query(Task).filter_by(parent_id=task_id).all()
    count = 0
    for t in to_cancel:
        t.cancel_requested = True
        if t.status not in ("completed", "failed"):
            t.status = "cancelled"
            t.completed_at = datetime.now(UTC)
        jobs = db.query(SchedulerJob).filter_by(task_id=t.id).all()
        for j in jobs:
            if j.status in ("queued", "running"):
                j.status = "cancelled"
        count += 1
    db.commit()
    return {"found": True, "cancelled": count}
