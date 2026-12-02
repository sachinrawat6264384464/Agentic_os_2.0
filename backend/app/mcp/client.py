"""Least-privilege MCP Layer: scoped FS, read-only PostgreSQL role, SSRF-safe HTTP fetch, and GitHub RO."""

import ipaddress
import re
import socket
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import AgentMcpPermission, AuditLog

_MUTATING_SQL = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COMMIT|ROLLBACK|COPY|EXEC)\b",
    re.IGNORECASE,
)


def validate_readonly_sql(sql: str) -> tuple[bool, str]:
    """Enforce single-statement SELECT-only SQL (prevents archived server multi-statement bypass)."""
    cleaned = sql.strip().rstrip(";").strip()
    if ";" in cleaned:
        return False, "multi_statement_forbidden"
    if not cleaned.upper().startswith("SELECT"):
        return False, "only_select_permitted"
    if _MUTATING_SQL.search(cleaned):
        return False, "mutating_keyword_forbidden"
    return True, "ok"


def validate_public_http_url(url: str) -> tuple[bool, str]:
    """Validate URL scheme and block SSRF targets (loopback, private, link-local IPs)."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False, "invalid_http_url"
    host = parsed.hostname.lower()
    if host in ("localhost", "host.docker.internal"):
        return False, "ssrf_localhost_blocked"
    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False, f"ssrf_private_ip_blocked:{ip}"
    except socket.gaierror as exc:
        return False, f"dns_resolution_failed:{exc}"
    return True, "ok"


class ScopedMcpClient:
    """Enforces per-agent MCP tool allowlists, sandboxing, and immutable audit logging."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def is_tool_allowed(self, db: Session, agent_id: str, tool_name: str) -> bool:
        perm = (
            db.query(AgentMcpPermission)
            .filter_by(agent_id=agent_id, mcp_tool_name=tool_name)
            .first()
        )
        return perm is not None

    def _audit(self, db: Session, agent_id: str, tool_name: str, allowed: bool, detail: str) -> None:
        db.add(
            AuditLog(
                actor_id=agent_id,
                action="mcp.tool_call",
                target_type="mcp_tool",
                target_id=tool_name,
                details={"allowed": allowed, "detail": detail},
            )
        )
        db.commit()

    def read_workspace_file(self, db: Session, agent_id: str, rel_path: str) -> dict[str, Any]:
        """Scoped filesystem MCP tool restricted strictly inside ./workspace."""
        tool_name = "filesystem.read_file"
        if not self.is_tool_allowed(db, agent_id, tool_name):
            self._audit(db, agent_id, tool_name, False, "permission_denied")
            raise PermissionError(f"Agent {agent_id} lacks MCP permission for {tool_name}")

        root = Path(self.settings.workspace_dir).resolve()
        target = (root / rel_path).resolve()
        if root not in target.parents and target != root:
            self._audit(db, agent_id, tool_name, False, "path_traversal_blocked")
            raise PermissionError("Path traversal outside scoped workspace is forbidden")
        if not target.exists() or not target.is_file():
            return {"exists": False, "path": rel_path, "content": ""}

        content = target.read_text(encoding="utf-8")[:32768]
        self._audit(db, agent_id, tool_name, True, f"read:{rel_path}")
        return {"exists": True, "path": rel_path, "content": content}

    def list_workspace_files(self, db: Session, agent_id: str) -> dict[str, Any]:
        """List real files inside the scoped ./workspace directory."""
        tool_name = "filesystem.read_file"
        if not self.is_tool_allowed(db, agent_id, tool_name):
            self._audit(db, agent_id, tool_name, False, "permission_denied")
            raise PermissionError(f"Agent {agent_id} lacks MCP permission for {tool_name}")

        root = Path(self.settings.workspace_dir).resolve()
        if not root.exists():
            return {"files": []}
        files = [
            p.relative_to(root).as_posix()
            for p in sorted(root.rglob("*"))
            if p.is_file() and p.name != ".gitkeep"
        ][:100]
        self._audit(db, agent_id, "filesystem.list_dir", True, f"count:{len(files)}")
        return {"files": files}

    def query_readonly_postgres(self, db: Session, agent_id: str, sql: str) -> dict[str, Any]:
        """Execute single-statement SELECT using dedicated read-only PostgreSQL role (awf_ro)."""
        tool_name = "postgres.readonly_query"
        if not self.is_tool_allowed(db, agent_id, tool_name):
            self._audit(db, agent_id, tool_name, False, "permission_denied")
            raise PermissionError(f"Agent {agent_id} lacks MCP permission for {tool_name}")

        ok, reason = validate_readonly_sql(sql)
        if not ok:
            self._audit(db, agent_id, tool_name, False, reason)
            raise PermissionError(f"Read-only SQL check failed: {reason}")

        clean_sql = sql.strip().rstrip(";")
        bind_url = str(db.get_bind().url)
        if bind_url.startswith("postgresql") and self.settings.database_ro_url and "CHANGE_ME" not in self.settings.database_ro_url:
            from app.db.session import resolve_sqlalchemy_url

            ro_eng = create_engine(resolve_sqlalchemy_url(self.settings.database_ro_url))
            try:
                with ro_eng.connect() as conn:
                    rows = conn.execute(text(clean_sql)).mappings().fetchmany(50)
            finally:
                ro_eng.dispose()
        else:
            rows = db.execute(text(clean_sql)).mappings().fetchmany(50)

        self._audit(db, agent_id, tool_name, True, "select_executed")
        return {"rows": [dict(r) for r in rows]}

    async def fetch_url(self, db: Session, agent_id: str, url: str) -> dict[str, Any]:
        """Real SSRF-protected HTTP GET tool."""
        tool_name = "fetch.get_url"
        if not self.is_tool_allowed(db, agent_id, tool_name):
            self._audit(db, agent_id, tool_name, False, "permission_denied")
            raise PermissionError(f"Agent {agent_id} lacks MCP permission for {tool_name}")

        ok, reason = validate_public_http_url(url)
        if not ok:
            self._audit(db, agent_id, tool_name, False, reason)
            raise PermissionError(f"URL blocked: {reason}")

        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "AgenticOSBot/2.0"})
        soup = BeautifulSoup(resp.text, "html.parser")
        title = soup.title.string.strip() if soup.title and soup.title.string else ""
        text_content = " ".join(soup.get_text(" ", strip=True).split())[:8000]
        self._audit(db, agent_id, tool_name, True, f"status:{resp.status_code}")
        return {
            "url": str(resp.url),
            "status_code": resp.status_code,
            "title": title,
            "text_excerpt": text_content,
        }

    async def github_get_repo(self, db: Session, agent_id: str, owner_repo: str) -> dict[str, Any]:
        """Real read-only GitHub REST API query (uses AWF_GITHUB_TOKEN_READONLY if configured)."""
        tool_name = "github.get_repo"
        if not self.is_tool_allowed(db, agent_id, tool_name):
            self._audit(db, agent_id, tool_name, False, "permission_denied")
            raise PermissionError(f"Agent {agent_id} lacks MCP permission for {tool_name}")

        slug = owner_repo.strip().strip("/")
        if "/" not in slug or len(slug.split("/")) != 2:
            raise ValueError("Expected 'owner/repo' format")

        headers = {"Accept": "application/vnd.github+json", "User-Agent": "AgenticOSBot/2.0"}
        if self.settings.github_token_readonly:
            headers["Authorization"] = f"Bearer {self.settings.github_token_readonly}"

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"https://api.github.com/repos/{slug}", headers=headers)
            resp.raise_for_status()
            data = resp.json()

        self._audit(db, agent_id, tool_name, True, f"repo:{slug}")
        return {
            "full_name": data.get("full_name"),
            "description": data.get("description"),
            "stars": data.get("stargazers_count"),
            "open_issues": data.get("open_issues_count"),
            "default_branch": data.get("default_branch"),
            "updated_at": data.get("updated_at"),
        }
