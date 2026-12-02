"""Keyword Research Agent (dept_keyword) — strictly prohibits fabricated search volumes."""

from typing import Any

from sqlalchemy.orm import Session

from app.agents.base import BaseDepartmentAgent
from app.config import get_settings
from app.contracts.messages import AgentResult, TaskAssignment


def classify_keyword_intent(keyword: str) -> str:
    """Deterministic fallback intent classifier when LLM is not invoked."""
    kw = keyword.lower()
    if any(w in kw for w in ("buy", "price", "pricing", "hire", "service", "quote")):
        return "transactional"
    if any(w in kw for w in ("best", "top", "vs", "review", "compare")):
        return "commercial"
    if any(w in kw for w in ("login", "dashboard", "docs")):
        return "navigational"
    return "informational"


class KeywordAgent(BaseDepartmentAgent):
    agent_id = "dept_keyword"
    department = "keyword"

    async def execute(self, db: Session, assignment: TaskAssignment) -> AgentResult:
        env = assignment.envelope
        cfg = get_settings()
        seeds: list[str] = list(env.inputs.get("seeds", []))
        has_provider = cfg.keyword_provider != "none" and bool(cfg.keyword_api_key)

        rows: list[dict[str, Any]] = []
        for kw in seeds:
            rows.append(
                {
                    "keyword": kw,
                    "intent": classify_keyword_intent(kw),
                    "monthly_volume": env.inputs.get("volumes", {}).get(kw, "unavailable")
                    if has_provider
                    else "unavailable",
                    "difficulty": "unavailable" if not has_provider else env.inputs.get("difficulty", {}).get(kw, "unavailable"),
                }
            )

        return AgentResult(
            task_id=env.task_id,
            agent_id=self.agent_id,
            status="completed",
            output={
                "provider_configured": has_provider,
                "keywords": rows,
                "note": "Real search volume unavailable without configured provider API."
                if not has_provider
                else "Provider metrics attached.",
            },
        )
