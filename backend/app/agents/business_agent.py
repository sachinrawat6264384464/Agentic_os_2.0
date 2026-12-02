"""Business Intelligence Agent (dept_business) — market research & approval-gated proposals."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.agents.base import BaseDepartmentAgent, LlmExecutionError
from app.contracts.messages import AgentResult, TaskAssignment
from app.core.security import canonical_payload_hash
from app.db.models import Approval


class BusinessAgent(BaseDepartmentAgent):
    agent_id = "dept_business"
    department = "business"

    async def execute(self, db: Session, assignment: TaskAssignment) -> AgentResult:
        env = assignment.envelope
        is_outbound = bool(env.inputs.get("outbound", False))
        try:
            resp = await self.safe_llm_chat(
                db,
                env.task_id,
                [
                    {
                        "role": "system",
                        "content": "You are the Business Intelligence Agent. Draft factual market/proposal analysis without fabricating client stats.",
                    },
                    {"role": "user", "content": f"Goal: {env.description}\nInputs: {env.inputs}"},
                ],
            )
        except LlmExecutionError as exc:
            return AgentResult(task_id=env.task_id, agent_id=self.agent_id, status="failed", errors=[str(exc)])

        if is_outbound:
            payload = {"proposal": resp.content, "target": env.inputs.get("target", "client")}
            p_hash = canonical_payload_hash({"action_type": "publish_content", "payload": payload})
            approval = Approval(
                task_id=env.task_id,
                agent_id=self.agent_id,
                action_type="publish_content",
                summary=f"Approve outbound business proposal: {env.description[:80]}",
                payload_preview=payload,
                payload_hash=p_hash,
                status="pending",
                expires_at=datetime.now(UTC) + timedelta(hours=24),
            )
            db.add(approval)
            db.flush()
            return AgentResult(
                task_id=env.task_id,
                agent_id=self.agent_id,
                status="needs_approval",
                output={"proposal": resp.content, "approval_id": str(approval.id), "payload_hash": p_hash},
            )

        return AgentResult(
            task_id=env.task_id,
            agent_id=self.agent_id,
            status="completed",
            output={"analysis": resp.content},
        )
