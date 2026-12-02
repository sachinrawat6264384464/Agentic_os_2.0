"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { AuthRequiredError, apiFetch } from "@/lib/api";

interface McpConn {
  id: string;
  name: string;
  transport: string;
  endpoint_or_cmd: string;
  enabled: boolean;
}

interface McpPerm {
  agent_id: string;
  mcp_tool_name: string;
}

export default function IntegrationsPage() {
  const [status, setStatus] = useState<Record<string, unknown> | null>(null);
  const [mcps, setMcps] = useState<McpConn[]>([]);
  const [perms, setPerms] = useState<McpPerm[]>([]);
  const [needsAuth, setNeedsAuth] = useState(false);
  const [agentId, setAgentId] = useState("mgr_central");
  const [toolName, setToolName] = useState("filesystem.list_dir");
  const [arg, setArg] = useState("");
  const [mcpOut, setMcpOut] = useState("");

  useEffect(() => {
    Promise.all([
      apiFetch<Record<string, unknown>>("/api/v1/system/status"),
      apiFetch<McpConn[]>("/api/v1/mcp/connections"),
      apiFetch<McpPerm[]>("/api/v1/mcp/permissions"),
    ])
      .then(([s, m, p]) => {
        setStatus(s);
        setMcps(m);
        setPerms(p);
      })
      .catch((e) => {
        if (e instanceof AuthRequiredError) setNeedsAuth(true);
      });
  }, []);

  async function runMcpTest(e: React.FormEvent) {
    e.preventDefault();
    setMcpOut("");
    try {
      const res = await apiFetch<unknown>("/api/v1/mcp/execute", {
        method: "POST",
        body: JSON.stringify({ agent_id: agentId, tool_name: toolName, argument: arg }),
      });
      setMcpOut(JSON.stringify(res, null, 2));
    } catch (err) {
      setMcpOut(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <AppShell title="Integrations & Scoped MCP Layer">
      {needsAuth && (
        <div className="flex items-center justify-between rounded-lg border border-blue-500/30 bg-blue-600/10 p-4 text-xs">
          <span>Sign in to inspect live system probes and test scoped MCP tools.</span>
          <Link href="/login" className="rounded bg-blue-600 px-3 py-1.5 font-medium text-white">
            Sign In
          </Link>
        </div>
      )}

      {status && (
        <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2 text-xs">
          <div className="font-semibold text-blue-300">Live Infrastructure Status</div>
          <pre className="overflow-x-auto text-[#cbd5e1]">{JSON.stringify(status, null, 2)}</pre>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
        {mcps.map((m) => (
          <div key={m.id} className="rounded-lg border border-[#1e2536] bg-[#111520] p-4">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-blue-300">{m.name}</span>
              <span className={m.enabled ? "text-emerald-300" : "text-amber-300"}>
                {m.enabled ? "enabled" : "disabled"}
              </span>
            </div>
            <div className="mt-1 font-mono text-[#8b95ad]">
              {m.transport} · {m.endpoint_or_cmd}
            </div>
          </div>
        ))}
      </div>

      <form onSubmit={runMcpTest} className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-3 text-xs">
        <div className="font-semibold text-blue-300">Execute Scoped MCP Tool (Least-Privilege Test)</div>
        <div className="flex flex-wrap gap-2">
          <select
            value={agentId}
            onChange={(e) => setAgentId(e.target.value)}
            className="rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5"
          >
            <option value="mgr_central">mgr_central</option>
            <option value="dept_research">dept_research</option>
            <option value="dept_reporting">dept_reporting</option>
            <option value="dept_dev">dept_dev</option>
            <option value="dept_email">dept_email (no MCP perms)</option>
          </select>
          <select
            value={toolName}
            onChange={(e) => setToolName(e.target.value)}
            className="rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5"
          >
            <option value="filesystem.list_dir">filesystem.list_dir</option>
            <option value="filesystem.read_file">filesystem.read_file</option>
            <option value="postgres.readonly_query">postgres.readonly_query</option>
            <option value="fetch.get_url">fetch.get_url</option>
            <option value="github.get_repo">github.get_repo</option>
          </select>
          <input
            value={arg}
            onChange={(e) => setArg(e.target.value)}
            placeholder="Path, SQL SELECT, public URL, or owner/repo..."
            className="flex-1 min-w-48 rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5 outline-none"
          />
          <button type="submit" className="rounded bg-blue-600 px-3 py-1.5 text-white">
            Run MCP Tool
          </button>
        </div>
        {mcpOut && <pre className="overflow-x-auto rounded bg-[#0d1018] p-3 text-[#cbd5e1]">{mcpOut}</pre>}
      </form>

      {perms.length > 0 && (
        <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2 text-xs">
          <div className="font-semibold">Per-Agent MCP Allowlists</div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5">
            {perms.map((p, i) => (
              <div key={i} className="font-mono text-[#8b95ad]">
                {p.agent_id} → {p.mcp_tool_name}
              </div>
            ))}
          </div>
        </div>
      )}
    </AppShell>
  );
}
