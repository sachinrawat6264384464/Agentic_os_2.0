"""Central Manager Agent (mgr_central) — 10-node guarded state machine with DB checkpointing."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.registry import resolve_agent
from app.contracts.messages import (
    AgentMessage,
    AgentResult,
    TaskAssignment,
    TaskEnvelope,
)
from app.core.security import canonical_payload_hash
from app.db.models import (
    AgentHandoff,
    AgentMessageRecord,
    LangGraphCheckpoint,
    Skill,
    Task,
    WorkflowTrace,
)
from app.llm.provider import LlmClientProtocol, OllamaLlmClient, record_llm_usage


class ManagerState(BaseModel):
    """Persistent state serialized to langgraph_checkpoints after each node."""

    thread_id: str
    root_task_id: UUID
    correlation_id: UUID
    user_input: str
    inputs: dict[str, Any] = Field(default_factory=dict)
    intent: str = ""
    target_department: str = "research"
    selected_skills: list[str] = Field(default_factory=list)
    subtask_id: UUID | None = None
    agent_result: dict[str, Any] | None = None
    final_report: str = ""
    status: str = "running"
    iteration: int = 0
    replan_count: int = 0
    action_hashes: list[str] = Field(default_factory=list)
    trace_chain: list[str] = Field(default_factory=lambda: ["mgr_central"])
    errors: list[str] = Field(default_factory=list)


_DEPT_ROUTING_KEYWORDS: dict[str, tuple[str, ...]] = {
    "seo": ("seo", "broken link", "sitemap", "meta", "schema", "geo", "aeo", "crawl"),
    "keyword": ("keyword", "search volume", "intent", "content gap", "cluster"),
    "email": ("email", "gmail", "inbox", "mail"),
    "linkedin": ("linkedin", "li post", "linkedin post", "social post"),
    "development": ("code", "bug", "github", "pr ", "debug", "docs"),
    "business": ("market", "lead", "proposal", "client pitch", "competitor pricing"),
    "research": ("research", "trend", "news", "compare", "fact"),
    "reporting": (
        "huddle",
        "report",
        "summary",
        "company status",
        "kya hua",
        "kya kya",
        "task",
        "tasks",
        "pending",
        "approvals",
        "status",
        "kitne",
        "kaun",
        "dikhao",
        "batao",
    ),
}


def classify_department_deterministic(text: str) -> str:
    """Fast deterministic router fallback optimized for small 3B Ollama models."""
    lower = text.lower()
    for dept, keywords in _DEPT_ROUTING_KEYWORDS.items():
        if any(kw in lower for kw in keywords):
            return dept
    return "research"


class ManagerGraphRunner:
    """Executes the 10-node Manager orchestration loop with strict safety guards."""

    def __init__(
        self,
        llm: LlmClientProtocol | None = None,
        max_iterations: int = 12,
        max_replans: int = 3,
        max_handoff_depth: int = 3,
    ) -> None:
        self.llm = llm or OllamaLlmClient()
        self.max_iterations = max_iterations
        self.max_replans = max_replans
        self.max_handoff_depth = max_handoff_depth

    def _save_checkpoint(self, db: Session, state: ManagerState, step_index: int, node: str) -> None:
        existing = (
            db.query(LangGraphCheckpoint)
            .filter_by(thread_id=state.thread_id, step_index=step_index)
            .first()
        )
        if existing is None:
            db.add(
                LangGraphCheckpoint(
                    thread_id=state.thread_id,
                    step_index=step_index,
                    node_name=node,
                    state_json=state.model_dump(mode="json"),
                )
            )
            db.flush()

    def _is_cancelled(self, db: Session, task_id: UUID) -> bool:
        task = db.get(Task, task_id)
        return bool(task and task.cancel_requested)

    def _record_span(
        self,
        db: Session,
        trace_id: UUID,
        node_type: str,
        entity_id: str,
        status: str,
        outputs: dict[str, Any] | None = None,
    ) -> None:
        db.add(
            WorkflowTrace(
                trace_id=trace_id,
                node_type=node_type,
                entity_id=entity_id,
                status=status,
                outputs_summary=outputs or {},
                ended_at=datetime.now(UTC),
            )
        )
        db.flush()

    def _check_repeated_action(self, state: ManagerState, action_name: str, args: dict[str, Any]) -> bool:
        sig = canonical_payload_hash({"action": action_name, "args": args})
        if state.action_hashes.count(sig) >= 2:
            return True
        state.action_hashes.append(sig)
        return False

    def validate_handoff(self, trace_chain: list[str], target_agent_id: str, depth: int) -> bool:
        """Prevent circular delegation and enforce max depth <= 3."""
        if depth > self.max_handoff_depth:
            return False
        if target_agent_id in trace_chain:
            return False
        return True

    async def run(self, db: Session, task: Task, user_input: str) -> ManagerState:
        """Run OBSERVE -> UNDERSTAND -> PLAN -> SELECT SKILLS -> DELEGATE -> EXECUTE -> MONITOR -> EVALUATE -> REPLAN -> REPORT."""
        state = ManagerState(
            thread_id=f"task-{task.id}",
            root_task_id=task.id,
            correlation_id=task.correlation_id,
            user_input=user_input,
            inputs=dict(task.inputs or {}),
        )
        task.status = "planning"
        task.started_at = datetime.now(UTC)
        db.flush()

        step_idx = 0
        nodes = [
            "observe",
            "understand",
            "plan",
            "select_skills",
            "delegate",
            "execute",
            "monitor",
            "evaluate",
            "report",
        ]

        idx = 0
        while idx < len(nodes):
            if state.iteration >= self.max_iterations:
                state.status = "failed"
                state.errors.append("max_iterations_exceeded")
                break
            if self._is_cancelled(db, task.id):
                state.status = "cancelled"
                task.status = "cancelled"
                db.commit()
                return state

            node = nodes[idx]
            state.iteration += 1
            step_idx += 1

            if node == "observe":
                self._record_span(db, state.correlation_id, "manager", "mgr_central:observe", "completed")
            elif node == "understand":
                dept = state.inputs.get("department") or classify_department_deterministic(state.user_input)
                state.target_department = str(dept)
                state.intent = f"delegate_to_{state.target_department}"
            elif node == "plan":
                if self._check_repeated_action(state, "plan", {"dept": state.target_department}):
                    state.status = "failed"
                    state.errors.append("repeated_action_loop_detected")
                    break
                self._record_span(
                    db,
                    state.correlation_id,
                    "planner",
                    "mgr_central:plan",
                    "completed",
                    {"department": state.target_department},
                )
            elif node == "select_skills":
                enabled_skills = db.query(Skill).filter_by(status="enabled").limit(5).all()
                state.selected_skills = [s.name for s in enabled_skills]
            elif node == "delegate":
                child_id = uuid4()
                subtask = Task(
                    id=child_id,
                    parent_id=task.id,
                    correlation_id=task.correlation_id,
                    department_key=state.target_department,
                    agent_id=f"dept_{state.target_department}",
                    description=state.user_input,
                    priority=task.priority,
                    status="running",
                    inputs=state.inputs,
                    started_at=datetime.now(UTC),
                )
                db.add(subtask)
                db.flush()
                state.subtask_id = child_id
                msg = AgentMessage(
                    correlation_id=task.correlation_id,
                    task_id=child_id,
                    sender_id="mgr_central",
                    recipient_id=subtask.agent_id,
                    message_type="task_assignment",
                    payload={"skills": state.selected_skills},
                )
                db.add(
                    AgentMessageRecord(
                        id=msg.message_id,
                        correlation_id=msg.correlation_id,
                        task_id=msg.task_id,
                        sender_id=msg.sender_id,
                        recipient_id=msg.recipient_id,
                        message_type=msg.message_type,
                        payload=msg.payload,
                    )
                )
                db.add(
                    AgentHandoff(
                        task_id=task.id,
                        child_task_id=child_id,
                        from_agent_id="mgr_central",
                        to_agent_id=subtask.agent_id,
                        reason=state.intent,
                        depth=1,
                    )
                )
                db.flush()
            elif node == "execute":
                agent = resolve_agent(db, state.target_department, llm=self.llm)
                if agent is None:
                    result = AgentResult(
                        task_id=state.subtask_id or task.id,
                        agent_id="mgr_central",
                        status="failed",
                        errors=[f"no_active_agent_for_department:{state.target_department}"],
                    )
                else:
                    subtask_id = state.subtask_id or task.id
                    envelope = TaskEnvelope(
                        task_id=subtask_id,
                        parent_id=task.id,
                        correlation_id=task.correlation_id,
                        department=state.target_department,
                        assigned_agent_id=agent.agent_id,
                        description=state.user_input,
                        priority=task.priority,  # type: ignore[arg-type]
                        inputs=state.inputs,
                        trace_chain=state.trace_chain,
                        handoff_depth=1,
                    )
                    assignment = TaskAssignment(
                        envelope=envelope,
                        selected_skills=state.selected_skills,
                    )
                    result = await agent.execute(db, assignment)
                state.agent_result = result.model_dump(mode="json")
                if state.subtask_id:
                    sub = db.get(Task, state.subtask_id)
                    if sub:
                        sub.status = "waiting_approval" if result.status == "needs_approval" else result.status
                        sub.result = state.agent_result
                        sub.completed_at = datetime.now(UTC) if result.status in ("completed", "failed") else None
            elif node == "monitor":
                task.status = "running"
            elif node == "evaluate":
                res_status = (state.agent_result or {}).get("status", "failed")
                res_errors = (state.agent_result or {}).get("errors", [])
                is_llm_down = any(str(e).startswith("llm_error:") for e in res_errors)
                if (
                    res_status == "failed"
                    and not is_llm_down
                    and state.replan_count < self.max_replans
                    and state.target_department != "research"
                ):
                    state.replan_count += 1
                    state.target_department = "research"
                    self._save_checkpoint(db, state, step_idx, "replan")
                    idx = nodes.index("plan")
                    continue
            elif node == "report":
                res = state.agent_result or {}
                res_status = res.get("status", "failed")
                if res_status == "needs_approval":
                    state.status = "waiting_approval"
                    state.final_report = (
                        f"Task routed to {state.target_department}. Draft ready; waiting for Owner approval."
                    )
                elif res_status == "completed":
                    state.status = "completed"
                    out = res.get("output") or {}
                    if state.target_department == "reporting" and isinstance(out, dict) and out.get("summary"):
                        state.final_report = str(out["summary"])
                    elif state.target_department in ("email", "linkedin") and isinstance(out, dict) and out.get("message"):
                        state.final_report = str(out["message"])
                    else:
                        try:
                            resp = await self.llm.chat(
                                [
                                    {
                                        "role": "system",
                                        "content": (
                                            "You are the Central Manager of Agentic_os 2.0. Reply directly to the Owner "
                                            "in concise Hinglish or English using ONLY the verified department result below. "
                                            "Never translate the Owner's words or invent facts."
                                        ),
                                    },
                                    {"role": "user", "content": f"Owner query: {state.user_input}\nResult: {out}"},
                                ]
                            )
                            record_llm_usage(db, "mgr_central", resp, task_id=task.id)
                            state.final_report = resp.content
                        except Exception as exc:
                            state.errors.append(f"manager_summary_llm_error:{exc}")
                            state.final_report = f"Completed by {state.target_department}: {out}"
                else:
                    state.status = "failed"
                    state.errors.extend(res.get("errors", []))
                    state.final_report = f"Task failed: {res.get('errors', ['unknown error'])}"

            self._save_checkpoint(db, state, step_idx, node)
            idx += 1

        if state.status == "failed" and not state.final_report:
            agent_errs = (state.agent_result or {}).get("errors", [])
            combined = state.errors + list(agent_errs)
            state.final_report = f"Task failed: {', '.join(combined) or 'unknown error'}"

        task.status = state.status
        task.result = {"report": state.final_report, "agent_result": state.agent_result, "errors": state.errors}
        if state.status in ("completed", "failed", "cancelled"):
            task.completed_at = datetime.now(UTC)
        db.commit()
        return state
