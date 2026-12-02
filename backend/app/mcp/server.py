"""Standalone JSON-RPC 2.0 stdio MCP server exposing scoped workspace & read-only PG tools."""

import json
import sys
from typing import Any

from app.db.session import get_session_factory, init_engine
from app.mcp.client import ScopedMcpClient

TOOLS_MANIFEST = [
    {"name": "filesystem.list_dir", "description": "List files inside scoped ./workspace"},
    {"name": "filesystem.read_file", "description": "Read a file inside scoped ./workspace"},
    {"name": "postgres.readonly_query", "description": "Run single-statement SELECT via awf_ro"},
]


def handle_rpc_request(req: dict[str, Any]) -> dict[str, Any]:
    """Handle initialize, tools/list, and tools/call JSON-RPC messages."""
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"protocolVersion": "2024-11-05", "serverInfo": {"name": "agentic-os-mcp", "version": "1.0.0"}},
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_MANIFEST}}
    if method == "tools/call":
        tool = params.get("name", "")
        args = params.get("arguments") or {}
        agent_id = str(args.get("agent_id", "mgr_central"))
        init_engine()
        with get_session_factory()() as db:
            mcp = ScopedMcpClient()
            if tool == "filesystem.list_dir":
                res = mcp.list_workspace_files(db, agent_id)
            elif tool == "filesystem.read_file":
                res = mcp.read_workspace_file(db, agent_id, str(args.get("path", "")))
            elif tool == "postgres.readonly_query":
                res = mcp.query_readonly_postgres(db, agent_id, str(args.get("sql", "")))
            else:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown tool: {tool}"}}
        return {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": json.dumps(res)}]}}

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unsupported method: {method}"}}


def main() -> None:
    """Stdio line-delimited JSON-RPC loop."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        resp = handle_rpc_request(json.loads(line))
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
