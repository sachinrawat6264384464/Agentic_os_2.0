"use client";

import { useEffect, useState } from "react";
import { ApprovalCard, ApprovalRow } from "@/components/ApprovalCard";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function SecurityPage() {
  const [approvals, setApprovals] = useState<ApprovalRow[]>([]);
  const [audit, setAudit] = useState<unknown[]>([]);

  function load() {
    apiFetch<ApprovalRow[]>("/api/v1/approvals").then(setApprovals).catch(() => {});
    apiFetch<unknown[]>("/api/v1/governance/audit").then(setAudit).catch(() => {});
  }

  useEffect(() => {
    load();
  }, []);

  return (
    <AppShell title="Security, Approvals & Audit Log">
      <div className="space-y-3">
        {approvals.map((a) => (
          <ApprovalCard key={a.id} item={a} onDecided={load} />
        ))}
      </div>
      <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2">
        <div className="text-sm font-medium">Immutable Audit Trail</div>
        <pre className="overflow-x-auto text-xs text-[#8b95ad]">{JSON.stringify(audit.slice(0, 20), null, 2)}</pre>
      </div>
    </AppShell>
  );
}
