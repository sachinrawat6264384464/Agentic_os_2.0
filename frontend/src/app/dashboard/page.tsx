"use client";

import { useEffect, useState } from "react";
import { AgentActivityPanel, AgentRow } from "@/components/AgentActivityPanel";
import { ApprovalCard, ApprovalRow } from "@/components/ApprovalCard";
import { AppShell } from "@/components/AppShell";
import { CommandBar } from "@/components/CommandBar";
import { MetricCard } from "@/components/MetricCard";
import { TaskRow, TaskTree } from "@/components/TaskTree";
import { apiFetch } from "@/lib/api";

export default function DashboardPage() {
  const [agents, setAgents] = useState<AgentRow[]>([]);
  const [tasks, setTasks] = useState<TaskRow[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRow[]>([]);
  const [lastReply, setLastReply] = useState("");

  function refresh() {
    apiFetch<AgentRow[]>("/api/v1/agents").then(setAgents).catch(() => {});
    apiFetch<TaskRow[]>("/api/v1/tasks").then(setTasks).catch(() => {});
    apiFetch<ApprovalRow[]>("/api/v1/approvals").then(setApprovals).catch(() => {});
  }

  useEffect(() => {
    refresh();
  }, []);

  const pendingApprovals = approvals.filter((a) => a.status === "pending");

  return (
    <AppShell title="Executive Command Center">
      <CommandBar
        onResult={(reply) => {
          setLastReply(reply);
          refresh();
        }}
      />
      {lastReply && (
        <div className="rounded-lg border border-blue-500/30 bg-[#111520] p-3 text-xs">{lastReply}</div>
      )}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <MetricCard label="Registered Agents" value={agents.length} sub="Manager + 8 Depts" />
        <MetricCard label="Total Tasks" value={tasks.length} />
        <MetricCard label="Pending Approvals" value={pendingApprovals.length} />
        <MetricCard label="Local LLM" value="Ollama" sub="Concurrency cap: 1" />
      </div>
      <AgentActivityPanel agents={agents} />
      {pendingApprovals.length > 0 && (
        <div className="space-y-2">
          <div className="text-sm font-medium text-amber-300">Approvals Required</div>
          {pendingApprovals.map((a) => (
            <ApprovalCard key={a.id} item={a} onDecided={refresh} />
          ))}
        </div>
      )}
      <TaskTree tasks={tasks.slice(0, 12)} onUpdated={refresh} />
    </AppShell>
  );
}
