"use client";

import { apiFetch } from "@/lib/api";

export interface ApprovalRow {
  id: string;
  agent_id: string;
  action_type: string;
  summary: string;
  payload_hash: string;
  status: string;
}

export function ApprovalCard({ item, onDecided }: { item: ApprovalRow; onDecided?: () => void }) {
  async function decide(decision: "approved" | "rejected") {
    await apiFetch(`/api/v1/approvals/${item.id}/decide`, {
      method: "POST",
      body: JSON.stringify({ decision, note: "Decided from Owner UI" }),
    });
    onDecided?.();
  }

  return (
    <div className="rounded-lg border border-amber-500/30 bg-[#111520] p-4 space-y-2 text-xs">
      <div className="flex items-center justify-between">
        <span className="font-semibold text-amber-300">{item.action_type}</span>
        <span className="font-mono text-[#8b95ad]">{item.status}</span>
      </div>
      <div>{item.summary}</div>
      <div className="font-mono text-[10px] text-[#64708a]">sha256: {item.payload_hash}</div>
      {item.status === "pending" && (
        <div className="flex gap-2 pt-1">
          <button onClick={() => decide("approved")} className="rounded bg-emerald-600 px-3 py-1 text-white">
            Approve
          </button>
          <button onClick={() => decide("rejected")} className="rounded bg-red-600/30 px-3 py-1 text-red-200">
            Reject
          </button>
        </div>
      )}
    </div>
  );
}
