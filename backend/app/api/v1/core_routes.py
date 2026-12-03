"""Core API v1 routes for Chat, Tasks, Agents, Skills, Approvals, Events, Huddle, Memory, Governance."""

import hmac
import json
import time
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agents.registry import resolve_agent
from app.config import get_settings
from app.contracts.messages import TaskAssignment, TaskEnvelope
from app.core.security import get_current_user_claims, require_role, verify_hmac
from app.db.models import (
    Agent,
    AgentMcpPermission,
    Approval,
    AuditLog,
    Conversation,
    Department,
    EmailRecord,
    ExecutionLog,
    LinkedInPost,
    LlmUsage,
    McpConnection,
    Message,
    Notification,
    ResearchReport,
    Skill,
    Task,
    WorkflowDefinition,
    WorkflowExecution,
    WorkflowTrace,
)
from app.db.session import get_db
from app.dynamic_agents.creator import activate_approved_department, propose_dynamic_department
from app.governance.service import decide_approval, emergency_stop_all, set_agent_status
from app.huddle.service import generate_daily_huddle
from app.integrations.email_client import is_email_configured, send_smtp_email, sync_imap_inbox
from app.integrations.linkedin_client import is_linkedin_configured, publish_linkedin_post
from app.llm.provider import LlmClientProtocol, OllamaLlmClient
from app.manager.graph import ManagerGraphRunner
from app.mcp.client import ScopedMcpClient
from app.memory.service import MemoryService
from app.n8n.client import N8nClient, process_inbound_n8n_event, verify_approval_for_execution
from app.notifications.service import mark_notification_read
from app.proactive.engine import evaluate_proactive_event
from app.scheduler.manager import cancel_task_tree, schedule_task_job
from app.scheduler.worker import dispatch_next_job
from app.skills.registry import activate_approved_skill, find_skills, import_quarantined_skill

router = APIRouter()


def get_llm_client() -> LlmClientProtocol:
    """Dependency returning configured LLM client (overrideable in tests)."""
    return OllamaLlmClient()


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
    route_via_manager: bool = False


class ApprovalDecisionRequest(BaseModel):
    decision: str
    note: str = ""


class ApprovalVerifyRequest(BaseModel):
    action_type: str
    payload: dict[str, Any] = Field(default_factory=dict)


class DynamicDeptRequest(BaseModel):
    department_name: str = Field(min_length=2)
    goal_description: str = Field(min_length=5)
    channels: list[str] = Field(default_factory=list)


class QuarantineSkillRequest(BaseModel):
    skill_name: str = Field(min_length=1)
    source_type: str = "community"


class ProactiveEvaluateRequest(BaseModel):
    event_type: str
    source: str
    entity_id: str
    summary: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentStatusChangeRequest(BaseModel):
    new_status: str


class WorkflowTriggerRequest(BaseModel):
    webhook_path: str = Field(min_length=1)
    idempotency_key: str = Field(min_length=1)
    task_id: UUID | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class MemoryCreateRequest(BaseModel):
    collection: str = "knowledge"
    content: str = Field(min_length=1)
    department_key: str = "general"
    source_type: str = "note"
    trust_level: str = "owner_verified"


class McpPermissionRequest(BaseModel):
    agent_id: str = Field(min_length=1)
    mcp_tool_name: str = Field(min_length=1)
    grant: bool = True


class McpExecuteRequest(BaseModel):
    agent_id: str = "mgr_central"
    tool_name: str
    argument: str = ""


class SeoAuditRequest(BaseModel):
    url: str = Field(min_length=1)
    html: str = ""
    robots_txt: str | None = None


class KeywordAnalyzeRequest(BaseModel):
    seeds: list[str] = Field(min_length=1)


@router.post("/chat")
async def chat_with_manager(
    body: ChatRequest,
    claims: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
    llm: LlmClientProtocol = Depends(get_llm_client),
) -> dict[str, Any]:
    """Run Manager loop for a chat message and persist conversation + tasks."""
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

    runner = ManagerGraphRunner(llm=llm)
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
    assigned_agent = "mgr_central" if body.route_via_manager else f"dept_{body.department}"
    task = Task(
        department_key=body.department,
        agent_id=assigned_agent,
        description=body.description,
        priority=body.priority,
        inputs=body.inputs,
        status="queued",
    )
    db.add(task)
    db.flush()
    job = schedule_task_job(db, task)
    return {"task_id": str(task.id), "job_id": str(job.id), "status": task.status, "agent_id": assigned_agent}


@router.post("/tasks/dispatch-next")
async def dispatch_next_task(
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
    llm: LlmClientProtocol = Depends(get_llm_client),
) -> dict[str, Any]:
    """Execute the next ready queued task from SchedulerJob."""
    return await dispatch_next_job(db, llm=llm)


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
            "result": t.result,
            "created_at": t.created_at.isoformat(),
        }
        for t in rows
    ]


@router.get("/tasks/{task_id}")
def get_task_detail(
    task_id: UUID,
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    t = db.get(Task, task_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return {
        "id": str(t.id),
        "parent_id": str(t.parent_id) if t.parent_id else None,
        "correlation_id": str(t.correlation_id),
        "department": t.department_key,
        "agent_id": t.agent_id,
        "description": t.description,
        "priority": t.priority,
        "status": t.status,
        "inputs": t.inputs,
        "result": t.result,
        "cancel_requested": t.cancel_requested,
        "retry_count": t.retry_count,
        "created_at": t.created_at.isoformat(),
        "started_at": t.started_at.isoformat() if t.started_at else None,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
    }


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
            "error_message": s.error_message,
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
        {"id": a.id, "department": a.department_key, "role": a.role, "status": a.status}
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
    body: QuarantineSkillRequest,
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cfg = get_settings()
    q_dir = Path(cfg.skills_dir) / "_quarantine" / body.skill_name
    if not q_dir.exists():
        raise HTTPException(status_code=404, detail=f"Quarantine folder not found: {body.skill_name}")
    t = Task(department_key="management", agent_id="mgr_central", description=f"Scan skill {body.skill_name}")
    db.add(t)
    db.flush()
    imp = import_quarantined_skill(db, body.skill_name, body.source_type, q_dir, t.id)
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
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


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
            "payload_preview": a.payload_preview,
            "payload_hash": a.payload_hash,
            "status": a.status,
            "requested_at": a.requested_at.isoformat(),
        }
        for a in db.query(Approval).order_by(Approval.requested_at.desc()).limit(50).all()
    ]


@router.post("/approvals/{approval_id}/decide")
async def decide_approval_endpoint(
    approval_id: UUID,
    body: ApprovalDecisionRequest,
    claims: dict[str, Any] = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        appr = decide_approval(db, approval_id, body.decision, UUID(str(claims["sub"])), body.note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    result: dict[str, Any] = {"id": str(appr.id), "status": appr.status}
    if body.decision != "approved":
        return result

    ok, reason = verify_approval_for_execution(db, appr.id, appr.action_type, appr.payload_preview)
    if not ok:
        result["dispatched"] = False
        result["dispatch_error"] = reason
        return result

    cfg = get_settings()
    if appr.action_type == "send_email":
        payload = dict(appr.payload_preview or {})
        try:
            send_res = send_smtp_email(
                cfg,
                to_email=str(payload.get("to", "")),
                subject=str(payload.get("subject", "Re: Update")),
                body=str(payload.get("body", "")),
                in_reply_to=str(payload.get("gmail_message_id", "")),
            )
            task_row = db.get(Task, appr.task_id)
            if task_row is not None:
                task_row.status = "completed"
            db.add(
                ExecutionLog(
                    task_id=appr.task_id,
                    agent_id=appr.agent_id,
                    level="INFO",
                    message=f"Approved email reply sent to {payload.get('to', '')}",
                    meta=send_res,
                )
            )
            db.commit()
            result["dispatched"] = True
            result["dispatch_detail"] = send_res
        except Exception as exc:
            db.add(
                ExecutionLog(
                    task_id=appr.task_id,
                    agent_id=appr.agent_id,
                    level="ERROR",
                    message=f"Email dispatch failed after approval: {exc}",
                    meta={"to": payload.get("to", "")},
                )
            )
            db.commit()
            result["dispatched"] = False
            result["dispatch_error"] = str(exc)

    elif appr.action_type == "publish_linkedin_post":
        payload = dict(appr.payload_preview or {})
        try:
            pub_res = await publish_linkedin_post(cfg, commentary=str(payload.get("commentary", "")))
            post_id = payload.get("linkedin_post_id")
            if post_id:
                try:
                    post_row = db.get(LinkedInPost, UUID(str(post_id)))
                    if post_row is not None:
                        post_row.status = "published"
                        if pub_res.get("post_urn"):
                            post_row.post_urn = str(pub_res["post_urn"])
                except Exception:
                    pass
            task_row = db.get(Task, appr.task_id)
            if task_row is not None:
                task_row.status = "completed"
            db.add(
                ExecutionLog(
                    task_id=appr.task_id,
                    agent_id=appr.agent_id,
                    level="INFO",
                    message="Approved LinkedIn post published",
                    meta=pub_res,
                )
            )
            db.commit()
            result["dispatched"] = True
            result["dispatch_detail"] = pub_res
        except Exception as exc:
            db.add(
                ExecutionLog(
                    task_id=appr.task_id,
                    agent_id=appr.agent_id,
                    level="ERROR",
                    message=f"LinkedIn publish failed after approval: {exc}",
                    meta={"topic": payload.get("topic", "")},
                )
            )
            db.commit()
            result["dispatched"] = False
            result["dispatch_error"] = str(exc)

    return result


@router.post("/approvals/{approval_id}/verify")
def verify_approval_endpoint(
    approval_id: UUID,
    body: ApprovalVerifyRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ok, reason = verify_approval_for_execution(db, approval_id, body.action_type, body.payload)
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
    cfg = get_settings()
    if not verify_hmac(cfg.n8n_webhook_secret, x_timestamp, x_signature, raw_body):
        raise HTTPException(status_code=401, detail="invalid_hmac_or_timestamp")
    try:
        data = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail="invalid_json") from exc
    ok, msg, row = process_inbound_n8n_event(db, raw_body, x_timestamp, x_signature, data, cfg)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    if event_type.startswith("email.") and msg == "accepted":
        p = dict(data.get("payload", {}))
        gmail_id = str(p.get("gmail_message_id") or data.get("idempotency_key"))
        if db.query(EmailRecord).filter_by(gmail_message_id=gmail_id).first() is None:
            db.add(
                EmailRecord(
                    gmail_message_id=gmail_id,
                    thread_id=str(p.get("thread_id", "")),
                    sender=str(p.get("sender_email") or p.get("sender", "unknown")),
                    subject_summary=str(p.get("subject_summary") or p.get("subject", "(no subject)"))[:500],
                    classification=str(p.get("classification", event_type)),
                    priority=str(p.get("priority", "normal")),
                )
            )
            db.commit()
    return {"status": msg, "event_type": event_type, "execution_record_id": str(row.id) if row else None}


@router.post("/proactive/evaluate")
def trigger_proactive_check(
    body: ProactiveEvaluateRequest,
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return evaluate_proactive_event(db, body.event_type, body.source, body.entity_id, body.summary, body.metadata)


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
        db, body.collection, body.content, body.department_key, body.source_type, body.trust_level, sync_qdrant=True
    )
    return {"id": str(rec.id), "collection": rec.collection}


@router.get("/memory/search")
async def search_memory(
    q: str = "",
    collection: str = "knowledge",
    department: str | None = None,
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    svc = MemoryService()
    return await svc.search_semantic(db, q, collection=collection, department_key=department)


@router.delete("/memory/{memory_id}")
async def delete_memory(
    memory_id: UUID,
    _: dict[str, Any] = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    svc = MemoryService()
    deleted = await svc.delete_memory(db, memory_id, sync_qdrant=True)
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
    body: AgentStatusChangeRequest,
    claims: dict[str, Any] = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    try:
        ag = set_agent_status(db, agent_id, body.new_status, actor_id=str(claims["sub"]))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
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


@router.post("/workflows/trigger")
async def trigger_n8n_workflow(
    body: WorkflowTriggerRequest,
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Send an HMAC-signed trigger from FastAPI to an active n8n webhook and log execution."""
    client = N8nClient()
    try:
        resp = await client.trigger_workflow(
            body.webhook_path, body.idempotency_key, body.task_id, body.payload
        )
        wf_id = str(resp.get("workflow_id", body.webhook_path))
        if db.query(WorkflowExecution).filter_by(idempotency_key=body.idempotency_key).first() is None:
            db.add(
                WorkflowExecution(
                    workflow_id=wf_id,
                    execution_id=str(resp.get("execution_id", body.idempotency_key)),
                    idempotency_key=body.idempotency_key,
                    task_id=body.task_id,
                    status="completed",
                    payload=resp,
                )
            )
            db.commit()
        return {"triggered": True, "response": resp}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"n8n trigger failed: {exc}") from exc


def _require_n8n_internal_token(x_internal_token: str | None = Header(default=None)) -> None:
    """Authenticate internal scheduled n8n calls using constant-time token comparison."""
    expected = get_settings().n8n_internal_token.strip()
    if not expected or not hmac.compare_digest((x_internal_token or "").strip(), expected):
        raise HTTPException(status_code=401, detail="invalid_n8n_internal_token")


class LinkedInDraftTriggerRequest(BaseModel):
    topic: str = "Latest AI Agents, local LLMs, and practical engineering workflows"
    context: str = ""


class InternalDispatchRequest(BaseModel):
    description: str = Field(min_length=1)
    department: str = "research"
    priority: str = "normal"
    inputs: dict[str, Any] = Field(default_factory=dict)


class InternalNotifyRequest(BaseModel):
    event_type: str = "tech_trend"
    source: str = "n8n"
    entity_id: str = "alert"
    summary: str = Field(min_length=1)


@router.post("/internal/n8n/email-sync-and-triage")
def internal_n8n_email_sync(
    _: None = Depends(_require_n8n_internal_token),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Scheduled n8n WF-EML-01 endpoint: sync Gmail IMAP inbox and return preview for AI triage."""
    cfg = get_settings()
    try:
        sync_res = sync_imap_inbox(db, cfg, limit=15)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"IMAP sync failed: {exc}") from exc

    unread = int(sync_res.get("unread_count", 0))
    synced_new = int(sync_res.get("synced_new", 0))
    account = str(sync_res.get("account", cfg.email_address or "unconfigured"))
    emails_preview = list(sync_res.get("emails", []))[:5]
    now_ts = int(time.time() * 1000)
    summary_payload = {
        "workflow_id": "WF-EML-01",
        "account": account,
        "unread_count": unread,
        "synced_new": synced_new,
        "emails": emails_preview,
    }
    db.add(
        WorkflowExecution(
            workflow_id="WF-EML-01",
            execution_id=f"eml-{now_ts}",
            idempotency_key=f"wf-eml-01-{now_ts}",
            status="completed",
            payload={"account": account, "unread_count": unread, "synced_new": synced_new},
        )
    )
    if synced_new > 0:
        evaluate_proactive_event(
            db,
            event_type="important_client_email",
            source="WF-EML-01",
            entity_id=f"inbox-{unread}",
            summary=f"WF-EML-01 synced {synced_new} new email(s) ({unread} unread) for {account}.",
            cooldown_minutes=60,
        )
    db.commit()
    return {**summary_payload, "status": "completed", "configured": bool(sync_res.get("configured", False))}


@router.post("/internal/n8n/linkedin-daily-draft")
async def internal_n8n_linkedin_draft(
    body: LinkedInDraftTriggerRequest | None = None,
    _: None = Depends(_require_n8n_internal_token),
    db: Session = Depends(get_db),
    llm: LlmClientProtocol = Depends(get_llm_client),
) -> dict[str, Any]:
    """Scheduled n8n WF-LI-01 endpoint: draft an approval-gated LinkedIn post via dept_linkedin."""
    topic = (body.topic if body else "").strip() or "Latest AI Agents, local LLMs, and practical engineering workflows"
    extra_ctx = (body.context if body else "").strip()
    task = Task(
        department_key="management",
        agent_id="mgr_central",
        description=f"LinkedIn post likho: {topic}",
        inputs={"department": "linkedin", "topic": topic, "context": extra_ctx},
    )
    db.add(task)
    db.flush()
    state = await ManagerGraphRunner(llm=llm).run(db, task, task.description)

    now_ts = int(time.time() * 1000)
    db.add(
        WorkflowExecution(
            workflow_id="WF-LI-01",
            execution_id=f"li-{now_ts}",
            idempotency_key=f"wf-li-01-{now_ts}",
            task_id=task.id,
            status=state.status,
            payload={"workflow_id": "WF-LI-01", "topic": topic, "status": state.status},
        )
    )
    db.commit()
    return {
        "workflow_id": "WF-LI-01",
        "status": state.status,
        "task_id": str(task.id),
        "reply": state.final_report,
    }


@router.post("/internal/n8n/dispatch-task")
async def internal_n8n_dispatch_task(
    body: InternalDispatchRequest,
    _: None = Depends(_require_n8n_internal_token),
    db: Session = Depends(get_db),
    llm: LlmClientProtocol = Depends(get_llm_client),
) -> dict[str, Any]:
    """Execute a classified task routed by n8n WF-MGR-02 Switch router."""
    allowed_depts = {"research", "seo", "keyword", "email", "linkedin", "development", "business", "reporting"}
    dept = body.department if body.department in allowed_depts else "research"
    inputs = dict(body.inputs)
    inputs.setdefault("department", dept)
    task = Task(
        department_key="management",
        agent_id="mgr_central",
        description=body.description,
        priority=body.priority if body.priority in ("low", "normal", "high", "urgent") else "normal",
        inputs=inputs,
    )
    db.add(task)
    db.flush()
    state = await ManagerGraphRunner(llm=llm).run(db, task, body.description)
    return {
        "workflow_id": "WF-MGR-02",
        "task_id": str(task.id),
        "department": state.target_department,
        "status": state.status,
        "reply": state.final_report,
    }


@router.post("/internal/n8n/notify")
def internal_n8n_notify(
    body: InternalNotifyRequest,
    _: None = Depends(_require_n8n_internal_token),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Persist an n8n workflow triage summary or alert into ProactiveEvent + Notification."""
    return evaluate_proactive_event(
        db,
        event_type=body.event_type,
        source=body.source,
        entity_id=body.entity_id,
        summary=body.summary,
        cooldown_minutes=15,
    )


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
            "received_at": e.received_at.isoformat(),
        }
        for e in db.query(EmailRecord).order_by(EmailRecord.received_at.desc()).limit(50).all()
    ]


@router.post("/emails/sync")
def sync_emails_endpoint(
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cfg = get_settings()
    try:
        return sync_imap_inbox(db, cfg, limit=15)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"IMAP sync failed: {exc}") from exc


@router.get("/linkedin")
def list_linkedin_posts(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(p.id),
            "topic": p.topic,
            "post_type": p.post_type,
            "status": p.status,
            "post_urn": p.post_urn,
            "impressions": p.impressions_count,
            "likes": p.likes_count,
            "comments": p.comments_count,
            "content": p.content,
            "created_at": p.created_at.isoformat(),
        }
        for p in db.query(LinkedInPost).order_by(LinkedInPost.created_at.desc()).limit(50).all()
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


@router.get("/mcp/connections")
def list_mcp_connections(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "id": str(c.id),
            "name": c.name,
            "transport": c.transport,
            "endpoint_or_cmd": c.endpoint_or_cmd,
            "version_pin": c.version_pin,
            "enabled": c.enabled,
        }
        for c in db.query(McpConnection).order_by(McpConnection.name.asc()).all()
    ]


@router.get("/mcp/permissions")
def list_mcp_permissions(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> list[dict[str, str]]:
    return [
        {"agent_id": p.agent_id, "mcp_tool_name": p.mcp_tool_name}
        for p in db.query(AgentMcpPermission).order_by(AgentMcpPermission.agent_id.asc()).all()
    ]


@router.post("/mcp/permissions")
def update_mcp_permission(
    body: McpPermissionRequest,
    claims: dict[str, Any] = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    existing = (
        db.query(AgentMcpPermission)
        .filter_by(agent_id=body.agent_id, mcp_tool_name=body.mcp_tool_name)
        .first()
    )
    if body.grant and existing is None:
        db.add(AgentMcpPermission(agent_id=body.agent_id, mcp_tool_name=body.mcp_tool_name))
    elif not body.grant and existing is not None:
        db.delete(existing)
    db.add(
        AuditLog(
            actor_id=str(claims["sub"]),
            action="mcp.permission_update",
            target_type="agent",
            target_id=body.agent_id,
            details={"tool": body.mcp_tool_name, "grant": body.grant},
        )
    )
    db.commit()
    return {"agent_id": body.agent_id, "mcp_tool_name": body.mcp_tool_name, "granted": body.grant}


@router.post("/mcp/execute")
async def execute_mcp_tool(
    body: McpExecuteRequest,
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    mcp = ScopedMcpClient()
    try:
        if body.tool_name == "filesystem.list_dir":
            return mcp.list_workspace_files(db, body.agent_id)
        if body.tool_name == "filesystem.read_file":
            if not body.argument.strip():
                raise HTTPException(status_code=400, detail="File path argument is required")
            return mcp.read_workspace_file(db, body.agent_id, body.argument.strip())
        if body.tool_name == "postgres.readonly_query":
            return mcp.query_readonly_postgres(
                db, body.agent_id, body.argument or "SELECT id, role, status FROM agents"
            )
        if body.tool_name == "fetch.get_url":
            if not body.argument.strip():
                raise HTTPException(status_code=400, detail="URL argument is required")
            return await mcp.fetch_url(db, body.agent_id, body.argument.strip())
        if body.tool_name == "github.get_repo":
            if not body.argument.strip():
                raise HTTPException(status_code=400, detail="Expected owner/repo argument")
            return await mcp.github_get_repo(db, body.agent_id, body.argument.strip())
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    raise HTTPException(status_code=400, detail=f"Unsupported MCP tool: {body.tool_name}")


@router.post("/seo/audit")
async def run_seo_audit(
    body: SeoAuditRequest,
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
    llm: LlmClientProtocol = Depends(get_llm_client),
) -> dict[str, Any]:
    agent = resolve_agent(db, "seo", llm=llm)
    if agent is None:
        raise HTTPException(status_code=404, detail="SEO agent unavailable")
    task = Task(
        department_key="seo",
        agent_id="dept_seo",
        description=f"SEO audit for {body.url}",
        inputs=body.model_dump(),
        status="running",
    )
    db.add(task)
    db.flush()
    res = await agent.execute(
        db,
        TaskAssignment(
            envelope=TaskEnvelope(
                task_id=task.id,
                correlation_id=task.correlation_id,
                department="seo",
                assigned_agent_id="dept_seo",
                description=task.description,
                inputs=body.model_dump(),
            )
        ),
    )
    task.status = res.status
    task.result = res.model_dump(mode="json")
    db.commit()
    return {"task_id": str(task.id), "status": res.status, "output": res.output, "errors": res.errors}


@router.post("/keyword/analyze")
async def run_keyword_analysis(
    body: KeywordAnalyzeRequest,
    _: dict[str, Any] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
    llm: LlmClientProtocol = Depends(get_llm_client),
) -> dict[str, Any]:
    agent = resolve_agent(db, "keyword", llm=llm)
    if agent is None:
        raise HTTPException(status_code=404, detail="Keyword agent unavailable")
    task = Task(
        department_key="keyword",
        agent_id="dept_keyword",
        description="Keyword intent analysis",
        inputs={"seeds": body.seeds},
        status="running",
    )
    db.add(task)
    db.flush()
    res = await agent.execute(
        db,
        TaskAssignment(
            envelope=TaskEnvelope(
                task_id=task.id,
                correlation_id=task.correlation_id,
                department="keyword",
                assigned_agent_id="dept_keyword",
                description=task.description,
                inputs={"seeds": body.seeds},
            )
        ),
    )
    task.status = res.status
    task.result = res.model_dump(mode="json")
    db.commit()
    return {"task_id": str(task.id), "status": res.status, "output": res.output}


@router.get("/system/status")
async def live_system_status(
    _: dict[str, Any] = Depends(get_current_user_claims),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Probe Postgres, Host Ollama, Qdrant, n8n, and Redis status safely."""
    cfg = get_settings()
    pg_ok = False
    try:
        db.execute(text("SELECT 1"))
        pg_ok = True
    except Exception:
        pass

    ollama_info: dict[str, Any] = {"ok": False, "models": []}
    qdrant_ok = False
    n8n_ok = False
    async with httpx.AsyncClient(timeout=2.0) as client:
        try:
            r = await client.get(f"{cfg.ollama_base_url.rstrip('/')}/api/tags")
            if r.status_code == 200:
                ollama_info = {
                    "ok": True,
                    "models": [m.get("name") for m in r.json().get("models", [])],
                }
        except Exception:
            pass
        try:
            rq = await client.get(f"{cfg.qdrant_url.rstrip('/')}/collections")
            qdrant_ok = rq.status_code == 200
        except Exception:
            pass
        try:
            rn = await client.get(f"{cfg.n8n_base_url.rstrip('/')}/healthz")
            n8n_ok = rn.status_code == 200
        except Exception:
            pass

    return {
        "postgres": {"ok": pg_ok},
        "ollama": {**ollama_info, "chat_model": cfg.ollama_chat_model, "concurrency_cap": cfg.max_concurrent_local_llm_calls},
        "qdrant": {"ok": qdrant_ok, "url": cfg.qdrant_url},
        "n8n": {"ok": n8n_ok, "url": cfg.n8n_base_url},
        "redis": {"url": cfg.redis_url},
        "email": {"configured": is_email_configured(cfg), "address": cfg.email_address or "unconfigured"},
        "linkedin": {"configured": is_linkedin_configured(cfg), "author_urn": cfg.linkedin_author_urn or "unconfigured"},
        "llm_fallback": cfg.llm_fallback_provider,
    }
