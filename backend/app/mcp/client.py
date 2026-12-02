"""Least-privilege MCP Layer: per-agent allowlists, scoped FS, and custom read-only PG tool."""

import re
from pathlib import Path
from typing import Any

from sqlalchemy import text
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


class ScopedMcpClient:
    """Enforces per-agent MCP tool allowlists and sandboxing before execution."""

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
            return {"exists": False, "content": ""}

        content = target.read_text(encoding="utf-8")[:32768]
        self._audit(db, agent_id, tool_name, True, f"read:{rel_path}")
        return {"exists": True, "path": rel_path, "content": content}

    def list_workspace_files(self, db: Session, agent_id: str) -> dict[str, Any]:
        """List files inside the scoped ./workspace directory."""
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
        """Custom read-only PostgreSQL MCP tool replacing archived @modelcontextprotocol/server-postgres."""
        tool_name = "postgres.readonly_query"
        if not self.is_tool_allowed(db, agent_id, tool_name):
            self._audit(db, agent_id, tool_name, False, "permission_denied")
            raise PermissionError(f"Agent {agent_id} lacks MCP permission for {tool_name}")

        ok, reason = validate_readonly_sql(sql)
        if not ok:
            self._audit(db, agent_id, tool_name, False, reason)
            raise PermissionError(f"Read-only SQL check failed: {reason}")

        rows = db.execute(text(sql.strip().rstrip(";"))).mappings().fetchmany(50)
        self._audit(db, agent_id, tool_name, True, "select_executed")
        return {"rows": [dict(r) for r in rows]}
