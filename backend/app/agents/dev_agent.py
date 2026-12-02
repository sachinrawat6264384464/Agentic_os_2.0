"""Development Department Agent (dept_dev) — read-only code review, debugging, docs."""

from sqlalchemy.orm import Session

from app.agents.base import BaseDepartmentAgent, LlmExecutionError
from app.contracts.messages import AgentResult, TaskAssignment
from app.core.security import wrap_untrusted_data

_FORBIDDEN_DEV_KEYWORDS = ("merge pr", "git push", "deploy to prod", "production deploy")


class DevAgent(BaseDepartmentAgent):
    agent_id = "dept_dev"
    department = "development"

    async def execute(self, db: Session, assignment: TaskAssignment) -> AgentResult:
        env = assignment.envelope
        lower_desc = env.description.lower()
        if any(k in lower_desc for k in _FORBIDDEN_DEV_KEYWORDS):
            return AgentResult(
                task_id=env.task_id,
                agent_id=self.agent_id,
                status="failed",
                errors=["forbidden_action: merge/deploy prohibited for dept_dev"],
            )

        code_ctx = wrap_untrusted_data(str(env.inputs.get("code_snippet", "")), source="repo")
        try:
            resp = await self.safe_llm_chat(
                db,
                env.task_id,
                [
                    {
                        "role": "system",
                        "content": "You are a read-only Development Review Agent. Provide findings, root causes, and test recommendations.",
                    },
                    {"role": "user", "content": f"Task: {env.description}\n{code_ctx}"},
                ],
            )
        except LlmExecutionError as exc:
            return AgentResult(task_id=env.task_id, agent_id=self.agent_id, status="failed", errors=[str(exc)])
        return AgentResult(
            task_id=env.task_id,
            agent_id=self.agent_id,
            status="completed",
            output={"review": resp.content, "read_only": True},
        )
