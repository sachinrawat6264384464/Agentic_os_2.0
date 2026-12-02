"use client";

export interface AgentRow {
  id: string;
  department: string;
  role: string;
  status: string;
}

export function AgentActivityPanel({ agents }: { agents: AgentRow[] }) {
  return (
    <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2">
      <div className="text-sm font-medium">Live Workforce Status ({agents.length} Agents)</div>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
        {agents.map((a) => (
          <div key={a.id} className="rounded border border-[#1e2536] bg-[#0d1018] p-2.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-mono text-blue-300">{a.id}</span>
              <span
                className={`rounded px-1.5 py-0.5 ${
                  a.status === "active" ? "bg-emerald-500/20 text-emerald-300" : "bg-amber-500/20 text-amber-300"
                }`}
              >
                {a.status}
              </span>
            </div>
            <div className="mt-1 text-[#8b95ad]">{a.role}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
