"use client";

import { apiFetch } from "@/lib/api";

export interface TaskRow {
  id: string;
  parent_id: string | null;
  department: string;
  description: string;
  priority: string;
  status: string;
}

export function TaskTree({ tasks, onUpdated }: { tasks: TaskRow[]; onUpdated?: () => void }) {
  async function cancelTask(id: string) {
    await apiFetch(`/api/v1/tasks/${id}/cancel`, { method: "POST" });
    onUpdated?.();
  }

  return (
    <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2">
      <div className="text-sm font-medium">Task Tree</div>
      {tasks.map((t) => (
        <div
          key={t.id}
          className={`flex items-center justify-between rounded border border-[#1e2536] p-2.5 text-xs ${
            t.parent_id ? "ml-6 bg-[#0b0e15]" : "bg-[#0d1018]"
          }`}
        >
          <div>
            <span className="font-mono text-blue-300">[{t.department}]</span> {t.description}
          </div>
          <div className="flex items-center gap-2">
            <span className="rounded bg-slate-800 px-2 py-0.5">{t.status}</span>
            {["queued", "planning", "running", "waiting_approval"].includes(t.status) && (
              <button
                onClick={() => cancelTask(t.id)}
                className="rounded bg-red-600/20 px-2 py-0.5 text-red-300 hover:bg-red-600/30"
              >
                Cancel
              </button>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}
