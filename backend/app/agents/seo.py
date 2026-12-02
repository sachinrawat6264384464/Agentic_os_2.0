"""SEO Department Agent (dept_seo) — robots-respecting HTML, schema, and GEO/AEO analyzer."""

from typing import Any
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from app.agents.base import BaseDepartmentAgent
from app.contracts.messages import AgentResult, TaskAssignment


def analyze_html_seo(html: str, url: str = "") -> dict[str, Any]:
    """Deterministic on-page, technical, and GEO/AEO JSON-LD inspection."""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.string.strip() if soup.title and soup.title.string else None
    meta_desc_tag = soup.find("meta", attrs={"name": "description"})
    meta_desc = meta_desc_tag.get("content", "").strip() if meta_desc_tag else None
    canonical_tag = soup.find("link", attrs={"rel": "canonical"})
    canonical = canonical_tag.get("href") if canonical_tag else None
    h1_tags = [h.get_text(strip=True) for h in soup.find_all("h1")]
    json_ld_blocks = len(soup.find_all("script", attrs={"type": "application/ld+json"}))
    links = [a.get("href", "") for a in soup.find_all("a", href=True)]
    return {
        "url": url,
        "title": title,
        "title_length": len(title) if title else 0,
        "meta_description": meta_desc,
        "canonical": canonical,
        "h1_count": len(h1_tags),
        "json_ld_count": json_ld_blocks,
        "total_links": len(links),
        "geo_aeo_ready": json_ld_blocks > 0 and len(h1_tags) >= 1,
    }


def check_robots_allowed(robots_txt: str, target_url: str, user_agent: str = "AgenticOSBot") -> bool:
    """Respect robots.txt rules before crawling."""
    rp = RobotFileParser()
    rp.parse(robots_txt.splitlines())
    path = urlparse(target_url).path or "/"
    return rp.can_fetch(user_agent, path)


class SeoAgent(BaseDepartmentAgent):
    agent_id = "dept_seo"
    department = "seo"

    async def execute(self, db: Session, assignment: TaskAssignment) -> AgentResult:
        env = assignment.envelope
        if self.is_cancelled(db, env.task_id):
            return AgentResult(task_id=env.task_id, agent_id=self.agent_id, status="failed", errors=["cancelled"])

        target_url = str(env.inputs.get("url", ""))
        robots_txt = env.inputs.get("robots_txt")
        if robots_txt is not None and target_url and not check_robots_allowed(robots_txt, target_url):
            return AgentResult(
                task_id=env.task_id,
                agent_id=self.agent_id,
                status="failed",
                errors=["blocked_by_robots_txt"],
            )

        html = str(env.inputs.get("html", ""))
        audit = analyze_html_seo(html, target_url) if html else {"url": target_url, "status": "no_html_provided"}
        self.record_trace(db, env.correlation_id, "agent", self.agent_id, "completed", outputs_summary=audit)
        return AgentResult(
            task_id=env.task_id,
            agent_id=self.agent_id,
            status="completed",
            output={"audit": audit},
            sources=[{"url": target_url}] if target_url else [],
        )
