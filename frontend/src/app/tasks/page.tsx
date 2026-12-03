"use client";

import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { ApprovalCard, ApprovalRow } from "@/components/ApprovalCard";
import { TaskRow, TaskTree } from "@/components/TaskTree";
import { apiFetch } from "@/lib/api";

const DEPTS = ["research", "seo", "keyword", "email", "linkedin", "development", "business", "reporting"];

export default function TasksPage() {
  const [tasks, setTasks] = useState<TaskRow[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRow[]>([]);
  const [department, setDepartment] = useState("research");
  const [priority, setPriority] = useState("normal");
  const [description, setDescription] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  function load() {
    apiFetch<TaskRow[]>("/api/v1/tasks").then(setTasks).catch(() => {});
    apiFetch<ApprovalRow[]>("/api/v1/approvals").then(setApprovals).catch(() => {});
  }

  useEffect(() => {
    load();
  }, []);

  async function submitTask(e: React.FormEvent) {
    e.preventDefault();
    if (!description.trim()) return;
    setStatusMsg("");
    try {
      const created = await apiFetch<{ task_id: string }>("/api/v1/tasks", {
        method: "POST",
        body: JSON.stringify({ description, department, priority }),
      });
      setDescription("");
      setStatusMsg(`Queued task ${created.task_id}`);
      load();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : String(err));
    }
  }

  async function dispatchNext() {
    try {
      const res = await apiFetch<{ dispatched: boolean; status?: string; reason?: string }>(
        "/api/v1/tasks/dispatch-next",
        { method: "POST" }
      );
      setStatusMsg(res.dispatched ? `Dispatched task -> ${res.status}` : `Idle (${res.reason})`);
      load();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <AppShell title="Task Queue & Dependencies">
      <form onSubmit={submitTask} className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-3 text-xs">
        <div className="font-medium">Give New Task</div>
        <div className="flex flex-wrap gap-2">
          <select
            value={department}
            onChange={(e) => setDepartment(e.target.value)}
            className="rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5"
          >
            {DEPTS.map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>
          <select
            value={priority}
            onChange={(e) => setPriority(e.target.value)}
            className="rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5"
          >
            <option value="low">low</option>
            <option value="normal">normal</option>
            <option value="high">high</option>
            <option value="urgent">urgent</option>
          </select>
          <input
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Describe task for the department..."
            className="flex-1 min-w-48 rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5 outline-none"
          />
          <button type="submit" className="rounded bg-blue-600 px-3 py-1.5 text-white">
            Queue Task
          </button>
          <button type="button" onClick={dispatchNext} className="rounded bg-emerald-600 px-3 py-1.5 text-white">
            Run Next Queued
          </button>
        </div>
        {statusMsg && <div className="text-[#8b95ad]">{statusMsg}</div>}
      </form>
      <TaskTree tasks={tasks} onUpdated={load} />
      {approvals.some((a) => a.status === "pending") && (
        <div className="space-y-2 pt-2">
          <div className="text-xs font-semibold text-amber-300">Pending Owner Approvals</div>
          {approvals
            .filter((a) => a.status === "pending")
            .map((a) => (
              <ApprovalCard key={a.id} item={a} onDecided={load} />
            ))}
        </div>
      )}
    </AppShell>
  );
}
