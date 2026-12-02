"""Base Department Agent runtime with cancellation, budget, safe LLM call, and tracing hooks."""

from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.contracts.messages import AgentResult, TaskAssignment
from app.core.security import canonical_payload_hash
from app.db.models import AgentBudget, ExecutionLog, Task, WorkflowTrace
from app.llm.provider import LlmClientProtocol, LlmResponse, OllamaLlmClient, record_llm_usage


class LlmExecutionError(RuntimeError):
    """Raised when local/cloud LLM call fails cleanly."""


class BaseDepartmentAgent(ABC):
    """Common execution contract for all 8 core and dynamically created department agents."""

    agent_id: str
    department: str

    def __init__(self, llm: LlmClientProtocol | None = None) -> None:
        self.llm = llm or OllamaLlmClient()

    def is_cancelled(self, db: Session, task_id: UUID) -> bool:
        """Check database cancellation flag before executing costly steps."""
        task = db.get(Task, task_id)
        return bool(task and task.cancel_requested)

    def check_budget(self, db: Session) -> bool:
        """Verify agent has not exceeded daily cost budget."""
        budget = db.query(AgentBudget).filter_by(agent_id=self.agent_id).first()
        if budget is None:
            return True
        return budget.current_day_cost <= budget.max_cost_usd_daily

    async def safe_llm_chat(
        self,
        db: Session,
        task_id: UUID,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
    ) -> LlmResponse:
        """Invoke LLM under budget/error guards and persist usage."""
        if not self.check_budget(db):
            raise LlmExecutionError("budget_exceeded")
        try:
            resp = await self.llm.chat(messages, json_schema=json_schema)
        except Exception as exc:
            self.log_step(db, task_id, f"LLM call failed: {exc}", level="ERROR")
            raise LlmExecutionError(f"llm_error:{exc}") from exc
        record_llm_usage(db, self.agent_id, resp, task_id=task_id)
        return resp

    def log_step(
        self,
        db: Session,
        task_id: UUID,
        message: str,
        level: str = "INFO",
        meta: dict[str, Any] | None = None,
    ) -> None:
        db.add(
            ExecutionLog(
                task_id=task_id,
                agent_id=self.agent_id,
                level=level,
                message=message,
                meta=meta or {},
            )
        )
        db.flush()

    def record_trace(
        self,
        db: Session,
        trace_id: UUID,
        node_type: str,
        entity_id: str,
        status: str,
        inputs_summary: dict[str, Any] | None = None,
        outputs_summary: dict[str, Any] | None = None,
        error_message: str | None = None,
        duration_ms: int = 0,
    ) -> WorkflowTrace:
        span = WorkflowTrace(
            trace_id=trace_id,
            node_type=node_type,
            entity_id=entity_id,
            status=status,
            inputs_summary=inputs_summary or {},
            outputs_summary=outputs_summary or {},
            error_message=error_message,
            duration_ms=duration_ms,
            ended_at=datetime.now(UTC) if status in ("completed", "failed", "cancelled") else None,
        )
        db.add(span)
        db.flush()
        return span

    def build_approval_payload_hash(self, action_type: str, payload: dict[str, Any]) -> str:
        return canonical_payload_hash({"action_type": action_type, "payload": payload})

    @abstractmethod
    async def execute(self, db: Session, assignment: TaskAssignment) -> AgentResult:
        """Execute a delegated TaskAssignment and return a typed AgentResult."""
