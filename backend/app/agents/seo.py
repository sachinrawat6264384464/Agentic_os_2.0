"""SEO Department Agent (dept_seo) — live robots-respecting crawler, broken links, and GEO/AEO analyzer."""

from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from app.agents.base import BaseDepartmentAgent
from app.contracts.messages import AgentResult, TaskAssignment
from app.mcp.client import validate_public_http_url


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
        "links_sample": links[:10],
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

        target_url = str(env.inputs.get("url", "")).strip()
        robots_txt = env.inputs.get("robots_txt")
        html = str(env.inputs.get("html", ""))
        broken_links: list[dict[str, Any]] = []
        http_status: int | None = None

        # Live fetch when URL is provided without pre-fetched HTML
        if target_url and not html:
            ok, reason = validate_public_http_url(target_url)
            if not ok:
                return AgentResult(task_id=env.task_id, agent_id=self.agent_id, status="failed", errors=[reason])
            parsed = urlparse(target_url)
            robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
            try:
                async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
                    if robots_txt is None:
                        rb = await client.get(robots_url, headers={"User-Agent": "AgenticOSBot/2.0"})
                        if rb.status_code == 200:
                            robots_txt = rb.text
                    if robots_txt is not None and not check_robots_allowed(robots_txt, target_url):
                        return AgentResult(
                            task_id=env.task_id,
                            agent_id=self.agent_id,
                            status="failed",
                            errors=["blocked_by_robots_txt"],
                        )
                    resp = await client.get(target_url, headers={"User-Agent": "AgenticOSBot/2.0"})
                    http_status = resp.status_code
                    html = resp.text

                    # Check up to 5 discovered links for real broken links
                    soup = BeautifulSoup(html, "html.parser")
                    checked = 0
                    for a in soup.find_all("a", href=True):
                        href = a["href"].strip()
                        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
                            continue
                        abs_url = urljoin(target_url, href)
                        if not validate_public_http_url(abs_url)[0]:
                            continue
                        try:
                            lr = await client.head(abs_url, timeout=5.0)
                            if lr.status_code >= 400:
                                broken_links.append({"url": abs_url, "status": lr.status_code})
                        except Exception as exc:
                            broken_links.append({"url": abs_url, "error": str(exc)})
                        checked += 1
                        if checked >= 5:
                            break
            except Exception as exc:
                return AgentResult(
                    task_id=env.task_id,
                    agent_id=self.agent_id,
                    status="failed",
                    errors=[f"live_crawl_failed:{exc}"],
                )
        elif robots_txt is not None and target_url and not check_robots_allowed(robots_txt, target_url):
            return AgentResult(
                task_id=env.task_id,
                agent_id=self.agent_id,
                status="failed",
                errors=["blocked_by_robots_txt"],
            )

        if not html:
            return AgentResult(
                task_id=env.task_id,
                agent_id=self.agent_id,
                status="failed",
                errors=["missing_url_or_html"],
            )

        audit = analyze_html_seo(html, target_url)
        audit["http_status"] = http_status
        audit["broken_links"] = broken_links
        self.record_trace(db, env.correlation_id, "agent", self.agent_id, "completed", outputs_summary=audit)
        return AgentResult(
            task_id=env.task_id,
            agent_id=self.agent_id,
            status="completed",
            output={"audit": audit},
            sources=[{"url": target_url}] if target_url else [],
        )
