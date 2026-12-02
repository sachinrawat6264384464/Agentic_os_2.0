"""Core API v1 routes for Chat, Tasks, Agents, Skills, Approvals, Events, Huddle, Memory, Governance."""

from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.security import get_current_user_claims, require_role
from app.db.models import (
    Agent,
    Approval,
    AuditLog,
    Conversation,
    Department,
    EmailRecord,
    LlmUsage,
    Message,
    Notification,
    ResearchReport,
    Skill,
    Task,
    WhatsAppMessage,
    WorkflowExecution,
    WorkflowTrace,
)
from app.db.session import get_db
from app.dynamic_agents.creator import activate_approved_department, propose_dynamic_department
from app.governance.service import decide_approval, emergency_stop_all, set_agent_status
from app.huddle.service import generate_daily_huddle
from app.manager.graph import ManagerGraphRunner
from app.memory.service import MemoryService
from app.n8n.client import process_inbound_n8n_event, verify_approval_for_execution
from app.notifications.service import mark_notification_read
from app.proactive.engine import evaluate_proactive_event
from app.scheduler.manager import cancel_task_tree, schedule_task_job
from app.skills.registry import activate_approved_skill, find_skills, import_quarantined_skill

router = APIRouter()


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    conversation_id: UUID | None = None
    department: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)


class TaskCreateRequest(BaseModel):
    description: str = Field(min_length=1)
    department: str = "research"
    priority: str = "normal"
    inputs: dict[str, Any] = Field(default_factory=dict)


class ApprovalDecisionRequest(BaseModel):
    decision: str
    note: str = ""


class DynamicDeptRequest(BaseModel):
    department_name: str = Field(min_length=2)
    goal_description: str = Field(min_length=5)
    channels: list[str] = Field(default_factory=list)


class MemoryCreateRequest(BaseModel):
    collection: str = "knowledge"
    content: str = Field(min_length=1)
    department_key: str = "general"
    source_type: str = "note"
    trust_level: str = "owner_verified"


@router.post("/chat")
async def chat_with_manager(
    body: ChatRequest,
    claims: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run Manager loop synchronously for a chat message and persist conversation."""
    conv = db.get(Conversation, body.conversation_id) if body.conversation_id else None
    if conv is None:
        conv = Conversation(user_id=UUID(str(claims["sub"])), title=body.message[:80])
        db.add(conv)
        db.flush()

    db.add(Message(conversation_id=conv.id, role="user", content=body.message))
    inputs = dict(body.inputs)
    if body.department:
        inputs["department"] = body.department

    task = Task(
        department_key=body.department or "management",
        agent_id="mgr_central",
        description=body.message,
        inputs=inputs,
        status="queued",
    )
    db.add(task)
    db.commit()

    runner = ManagerGraphRunner()
    state = await runner.run(db, task, body.message)
    db.add(Message(conversation_id=conv.id, role="assistant", content=state.final_report))
    db.commit()
    return {
        "conversation_id": str(conv.id),
        "task_id": str(task.id),
        "status": state.status,
        "department": state.target_department,
        "reply": state.final_report,
        "agent_result": state.agent_result,
    }


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
def create_task(
    body: TaskCreateRequest,
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = Task(
        department_key=body.department,
        agent_id=f"dept_{body.department}",
        description=body.description,
        priority=body.priority,
        inputs=body.inputs,
        status="queued",
    )
    db.add(task)
    db.flush()
    job = schedule_task_job(db, task)
    return {"task_id": str(task.id), "job_id": str(job.id), "status": task.status}


@router.get("/tasks")
def list_tasks(
    status_filter: str | None = None,
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    q = db.query(Task)
    if status_filter:
        q = q.filter(Task.status == status_filter)
    rows = q.order_by(Task.created_at.desc()).limit(100).all()
    return [
        {
            "id": str(t.id),
            "parent_id": str(t.parent_id) if t.parent_id else None,
            "correlation_id": str(t.correlation_id),
            "department": t.department_key,
            "agent_id": t.agent_id,
            "description": t.description,
            "priority": t.priority,
            "status": t.status,
            "created_at": t.created_at.isoformat(),
        }
        for t in rows
    ]


@router.post("/tasks/{task_id}/cancel")
def cancel_task(
    task_id: UUID,
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = cancel_task_tree(db, task_id)
    if not res["found"]:
        raise HTTPException(status_code=404, detail="Task not found")
    return res


@router.get("/tasks/{task_id}/traces")
def get_task_traces(
    task_id: UUID,
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    spans = (
        db.query(WorkflowTrace)
        .filter_by(trace_id=task.correlation_id)
        .order_by(WorkflowTrace.started_at.asc())
        .all()
    )
    return [
        {
            "span_id": str(s.span_id),
            "node_type": s.node_type,
            "entity_id": s.entity_id,
            "status": s.status,
            "outputs_summary": s.outputs_summary,
            "started_at": s.started_at.isoformat(),
        }
        for s in spans
    ]


@router.get("/agents")
def list_agents(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "id": a.id,
            "department": a.department_key,
            "role": a.role,
            "status": a.status,
        }
        for a in db.query(Agent).all()
    ]


@router.get("/departments")
def list_departments(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "key": d.key,
            "name": d.name,
            "description": d.description,
            "is_dynamic": d.is_dynamic,
            "status": d.status,
        }
        for d in db.query(Department).all()
    ]


@router.post("/departments/propose")
def propose_department(
    body: DynamicDeptRequest,
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return propose_dynamic_department(db, body.department_name, body.goal_description, body.channels)


@router.post("/departments/{department_key}/activate")
def activate_department(
    department_key: str,
    _: dict[str, Any] = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return activate_approved_department(db, department_key)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/skills")
def list_skills(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {"id": str(s.id), "name": s.name, "description": s.description, "status": s.status}
        for s in db.query(Skill).order_by(Skill.name.asc()).all()
    ]


@router.get("/skills/search")
def search_skills(
    q: str,
    k: int = 5,
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return find_skills(db, q, k=k)


@router.post("/skills/quarantine")
def quarantine_skill(
    skill_name: str,
    source_type: str = "community",
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cfg = get_settings()
    q_dir = Path(cfg.skills_dir) / "_quarantine" / skill_name
    t = Task(department_key="management", agent_id="mgr_central", description=f"Scan skill {skill_name}")
    db.add(t)
    db.flush()
    imp = import_quarantined_skill(db, skill_name, source_type, q_dir, t.id)
    return {"import_id": str(imp.id), "scan_passed": imp.scan_passed, "report": imp.scan_report}


@router.post("/skills/{import_id}/activate")
def activate_skill(
    import_id: UUID,
    _: dict[str, Any] = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cfg = get_settings()
    try:
        sk = activate_approved_skill(db, import_id, Path(cfg.skills_dir))
        return {"name": sk.name, "status": sk.status}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get("/approvals")
def list_approvals(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(a.id),
            "task_id": str(a.task_id),
            "agent_id": a.agent_id,
            "action_type": a.action_type,
            "summary": a.summary,
            "payload_hash": a.payload_hash,
            "status": a.status,
            "requested_at": a.requested_at.isoformat(),
        }
        for a in db.query(Approval).order_by(Approval.requested_at.desc()).limit(50).all()
    ]


@router.post("/approvals/{approval_id}/decide")
def decide_approval_endpoint(
    approval_id: UUID,
    body: ApprovalDecisionRequest,
    claims: dict[str, Any] = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        appr = decide_approval(db, approval_id, body.decision, UUID(str(claims["sub"])), body.note)
        return {"id": str(appr.id), "status": appr.status}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/approvals/{approval_id}/verify")
def verify_approval_endpoint(
    approval_id: UUID,
    action_type: str,
    payload: dict[str, Any],
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ok, reason = verify_approval_for_execution(db, approval_id, action_type, payload)
    return {"permitted": ok, "reason": reason}


@router.post("/events/{event_type}")
async def receive_n8n_event(
    event_type: str,
    request: Request,
    x_timestamp: str | None = Header(default=None),
    x_signature: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    raw_body = await request.body()
    data = await request.json()
    ok, msg, row = process_inbound_n8n_event(db, raw_body, x_timestamp, x_signature, data)
    if not ok:
        raise HTTPException(status_code=401, detail=msg)
    return {"status": msg, "event_type": event_type, "execution_record_id": str(row.id) if row else None}


@router.post("/proactive/evaluate")
def trigger_proactive_check(
    event_type: str,
    source: str,
    entity_id: str,
    summary: str,
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return evaluate_proactive_event(db, event_type, source, entity_id, summary)


@router.post("/huddle/generate")
def create_huddle(
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    report = generate_daily_huddle(db)
    return {
        "id": str(report.id),
        "report_date": report.report_date.isoformat(),
        "snapshot": report.snapshot_json,
        "narrative": report.narrative_markdown,
    }


@router.get("/huddle/today")
def get_today_huddle(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    report = generate_daily_huddle(db)
    return {
        "id": str(report.id),
        "report_date": report.report_date.isoformat(),
        "snapshot": report.snapshot_json,
        "narrative": report.narrative_markdown,
    }


@router.get("/notifications")
def list_notifications(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(n.id),
            "type": n.notif_type,
            "priority": n.priority,
            "title": n.title,
            "body": n.body,
            "occurrence_count": n.occurrence_count,
            "status": n.status,
            "created_at": n.created_at.isoformat(),
        }
        for n in db.query(Notification).order_by(Notification.created_at.desc()).limit(50).all()
    ]


@router.post("/notifications/{notif_id}/read")
def read_notification(
    notif_id: UUID,
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = mark_notification_read(db, notif_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"id": str(row.id), "status": row.status}


@router.post("/memory")
async def add_memory(
    body: MemoryCreateRequest,
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    svc = MemoryService()
    rec = await svc.store_memory(
        db, body.collection, body.content, body.department_key, body.source_type, body.trust_level, sync_qdrant=False
    )
    return {"id": str(rec.id), "collection": rec.collection}


@router.get("/memory/search")
def search_memory(
    q: str,
    department: str | None = None,
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    svc = MemoryService()
    return svc.search_relational_fallback(db, q, department_key=department)


@router.delete("/memory/{memory_id}")
async def delete_memory(
    memory_id: UUID,
    _: dict[str, Any] = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    svc = MemoryService()
    deleted = await svc.delete_memory(db, memory_id, sync_qdrant=False)
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory record not found")
    return {"deleted": True}


@router.post("/governance/emergency-stop")
def emergency_stop(
    claims: dict[str, Any] = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    return emergency_stop_all(db, actor_id=str(claims["sub"]))


@router.post("/governance/agents/{agent_id}/status")
def change_agent_status(
    agent_id: str,
    new_status: str,
    claims: dict[str, Any] = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    ag = set_agent_status(db, agent_id, new_status, actor_id=str(claims["sub"]))
    if ag is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {"id": ag.id, "status": ag.status}


@router.get("/governance/audit")
def list_audit_logs(
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(a.id),
            "actor_id": a.actor_id,
            "action": a.action,
            "target": f"{a.target_type}:{a.target_id}",
            "details": a.details,
            "created_at": a.created_at.isoformat(),
        }
        for a in db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(100).all()
    ]


@router.get("/workflows")
def list_workflow_runs(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(w.id),
            "workflow_id": w.workflow_id,
            "status": w.status,
            "created_at": w.created_at.isoformat(),
        }
        for w in db.query(WorkflowExecution).order_by(WorkflowExecution.created_at.desc()).limit(50).all()
    ]


@router.get("/emails")
def list_emails(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(e.id),
            "sender": e.sender,
            "subject": e.subject_summary,
            "classification": e.classification,
            "priority": e.priority,
        }
        for e in db.query(EmailRecord).order_by(EmailRecord.received_at.desc()).limit(50).all()
    ]


@router.get("/whatsapp")
def list_whatsapp(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(w.id),
            "sender_hash": w.sender_hash,
            "summary": w.summary,
            "priority": w.priority,
        }
        for w in db.query(WhatsAppMessage).order_by(WhatsAppMessage.received_at.desc()).limit(50).all()
    ]


@router.get("/research")
def list_research(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(r.id),
            "title": r.title,
            "summary": r.summary,
            "sources": r.sources,
            "created_at": r.created_at.isoformat(),
        }
        for r in db.query(ResearchReport).order_by(ResearchReport.created_at.desc()).limit(50).all()
    ]


@router.get("/metrics/llm-usage")
def llm_usage_summary(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "agent_id": u.agent_id,
            "provider": u.provider,
            "model": u.model,
            "tokens_in": u.tokens_in,
            "tokens_out": u.tokens_out,
            "duration_ms": u.duration_ms,
        }
        for u in db.query(LlmUsage).order_by(LlmUsage.created_at.desc()).limit(100).all()
    ]
