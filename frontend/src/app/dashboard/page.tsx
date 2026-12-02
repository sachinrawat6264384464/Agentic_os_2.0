"use client";

import { useEffect, useState } from "react";
import { AgentActivityPanel, AgentRow } from "@/components/AgentActivityPanel";
import { ApprovalCard, ApprovalRow } from "@/components/ApprovalCard";
import { AppShell } from "@/components/AppShell";
import { CommandBar } from "@/components/CommandBar";
import { MetricCard } from "@/components/MetricCard";
import { TaskRow, TaskTree } from "@/components/TaskTree";
import { apiFetch } from "@/lib/api";

interface NotificationRow {
  id: string;
  priority: string;
  title: string;
  body: string;
  status: string;
  occurrence_count: number;
}

export default function DashboardPage() {
  const [agents, setAgents] = useState<AgentRow[]>([]);
  const [tasks, setTasks] = useState<TaskRow[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRow[]>([]);
  const [notifications, setNotifications] = useState<NotificationRow[]>([]);
  const [lastReply, setLastReply] = useState("");

  function refresh() {
    apiFetch<AgentRow[]>("/api/v1/agents").then(setAgents).catch(() => {});
    apiFetch<TaskRow[]>("/api/v1/tasks").then(setTasks).catch(() => {});
    apiFetch<ApprovalRow[]>("/api/v1/approvals").then(setApprovals).catch(() => {});
    apiFetch<NotificationRow[]>("/api/v1/notifications").then(setNotifications).catch(() => {});
  }

  useEffect(() => {
    refresh();
  }, []);

  async function markRead(id: string) {
    await apiFetch(`/api/v1/notifications/${id}/read`, { method: "POST" });
    refresh();
  }

  const pendingApprovals = approvals.filter((a) => a.status === "pending");
  const unreadNotifs = notifications.filter((n) => n.status === "unread");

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
        <MetricCard label="Unread Alerts" value={unreadNotifs.length} sub="Ollama concurrency: 1" />
      </div>
      <AgentActivityPanel agents={agents} />
      {unreadNotifs.length > 0 && (
        <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2 text-xs">
          <div className="font-medium text-blue-300">Unread Notifications</div>
          {unreadNotifs.slice(0, 5).map((n) => (
            <div key={n.id} className="flex items-center justify-between rounded border border-[#1e2536] bg-[#0d1018] p-2">
              <div>
                <span className="font-semibold">[{n.priority}] {n.title}:</span> {n.body}
              </div>
              <button onClick={() => markRead(n.id)} className="rounded bg-slate-800 px-2 py-1 hover:bg-slate-700">
                Mark Read
              </button>
            </div>
          ))}
        </div>
      )}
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
