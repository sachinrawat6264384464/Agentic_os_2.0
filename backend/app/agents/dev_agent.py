"""Development Department Agent (dept_dev) — read-only code review, debugging, docs."""

from sqlalchemy.orm import Session

from app.agents.base import BaseDepartmentAgent
from app.contracts.messages import AgentResult, TaskAssignment
from app.core.security import wrap_untrusted_data
from app.llm.provider import record_llm_usage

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
        resp = await self.llm.chat(
            [
                {
                    "role": "system",
                    "content": "You are a read-only Development Review Agent. Provide findings, root causes, and test recommendations.",
                },
                {"role": "user", "content": f"Task: {env.description}\n{code_ctx}"},
            ]
        )
        record_llm_usage(db, self.agent_id, resp, task_id=env.task_id)
        return AgentResult(
            task_id=env.task_id,
            agent_id=self.agent_id,
            status="completed",
            output={"review": resp.content, "read_only": True},
        )
