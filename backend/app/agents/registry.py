"""Agent Registry mapping departments and agent IDs to runtime implementations."""

from sqlalchemy.orm import Session

from app.agents.base import BaseDepartmentAgent, LlmExecutionError
from app.agents.business_agent import BusinessAgent
from app.agents.dev_agent import DevAgent
from app.agents.email_agent import EmailAgent
from app.agents.keyword import KeywordAgent
from app.agents.reporting_agent import ReportingAgent
from app.agents.research import ResearchAgent
from app.agents.seo import SeoAgent
from app.agents.linkedin_agent import LinkedInAgent
from app.contracts.messages import AgentResult, TaskAssignment
from app.db.models import Agent, AgentVersion
from app.llm.provider import LlmClientProtocol


class DynamicPromptAgent(BaseDepartmentAgent):
    """Runtime executor for dynamically created and Owner-approved agents."""

    def __init__(
        self,
        agent_id: str,
        department: str,
        system_prompt: str,
        llm: LlmClientProtocol | None = None,
    ) -> None:
        super().__init__(llm=llm)
        self.agent_id = agent_id
        self.department = department
        self.system_prompt = system_prompt

    async def execute(self, db: Session, assignment: TaskAssignment) -> AgentResult:
        env = assignment.envelope
        try:
            resp = await self.safe_llm_chat(
                db,
                env.task_id,
                [
                    {"role": "system", "content": self.system_prompt},
                    {"role": "user", "content": f"Goal: {env.description}\nInputs: {env.inputs}"},
                ],
            )
        except LlmExecutionError as exc:
            return AgentResult(task_id=env.task_id, agent_id=self.agent_id, status="failed", errors=[str(exc)])
        return AgentResult(
            task_id=env.task_id,
            agent_id=self.agent_id,
            status="completed",
            output={"response": resp.content},
        )


def resolve_agent(
    db: Session,
    department: str,
    llm: LlmClientProtocol | None = None,
) -> BaseDepartmentAgent | None:
    """Resolve an active department agent by department key."""
    static_map: dict[str, type[BaseDepartmentAgent]] = {
        "research": ResearchAgent,
        "seo": SeoAgent,
        "keyword": KeywordAgent,
        "email": EmailAgent,
        "linkedin": LinkedInAgent,
        "development": DevAgent,
        "business": BusinessAgent,
        "reporting": ReportingAgent,
    }
    agent_row = db.query(Agent).filter_by(department_key=department, status="active").first()
    if agent_row is None:
        return None
    if department in static_map:
        return static_map[department](llm=llm)
    if agent_row.active_version_id:
        ver = db.get(AgentVersion, agent_row.active_version_id)
        if ver is not None:
            return DynamicPromptAgent(
                agent_id=agent_row.id,
                department=department,
                system_prompt=ver.system_prompt,
                llm=llm,
            )
    return None
