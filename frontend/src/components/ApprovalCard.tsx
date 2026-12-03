"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";

export interface ApprovalRow {
  id: string;
  agent_id: string;
  action_type: string;
  summary: string;
  payload_preview?: Record<string, unknown>;
  payload_hash: string;
  status: string;
}

export function ApprovalCard({ item, onDecided }: { item: ApprovalRow; onDecided?: () => void }) {
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);

  async function decide(decision: "approved" | "rejected") {
    setBusy(true);
    setFeedback("");
    try {
      const res = await apiFetch<{
        id: string;
        status: string;
        dispatched?: boolean;
        dispatch_error?: string;
      }>(`/api/v1/approvals/${item.id}/decide`, {
        method: "POST",
        body: JSON.stringify({ decision, note: "Decided from Owner UI" }),
      });
      if (res.dispatched) {
        setFeedback(`Approved & dispatched live (${item.action_type}).`);
      } else if (res.dispatch_error) {
        setFeedback(`Approved, but live send skipped/failed: ${res.dispatch_error}`);
      } else {
        setFeedback(`Status: ${res.status}`);
      }
      onDecided?.();
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-lg border border-amber-500/30 bg-[#111520] p-4 space-y-2 text-xs">
      <div className="flex items-center justify-between">
        <span className="font-semibold text-amber-300">{item.action_type}</span>
        <span className="font-mono text-[#8b95ad]">{item.status}</span>
      </div>
      <div className="font-medium text-white">{item.summary}</div>
      {item.payload_preview && (
        <pre className="max-h-40 overflow-y-auto whitespace-pre-wrap rounded border border-[#1e2536] bg-[#0b0e15] p-2.5 text-[11px] text-[#cbd5e1]">
          {JSON.stringify(item.payload_preview, null, 2)}
        </pre>
      )}
      <div className="font-mono text-[10px] text-[#64708a]">sha256: {item.payload_hash}</div>
      {item.status === "pending" && (
        <div className="flex gap-2 pt-1">
          <button
            disabled={busy}
            onClick={() => decide("approved")}
            className="rounded bg-emerald-600 px-3 py-1 text-white disabled:opacity-50"
          >
            {busy ? "Processing..." : "Approve & Send"}
          </button>
          <button
            disabled={busy}
            onClick={() => decide("rejected")}
            className="rounded bg-red-600/30 px-3 py-1 text-red-200 disabled:opacity-50"
          >
            Reject
          </button>
        </div>
      )}
      {feedback && <div className="text-[11px] text-blue-300">{feedback}</div>}
    </div>
  );
}
