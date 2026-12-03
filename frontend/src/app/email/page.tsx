"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { ApprovalCard, ApprovalRow } from "@/components/ApprovalCard";
import { AuthRequiredError, apiFetch } from "@/lib/api";

interface EmailItem {
  id: string;
  sender: string;
  subject: string;
  classification: string;
  priority: string;
  received_at?: string;
}

export default function EmailPage() {
  const [emails, setEmails] = useState<EmailItem[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRow[]>([]);
  const [syncMsg, setSyncMsg] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [needsAuth, setNeedsAuth] = useState(false);

  function load() {
    Promise.all([
      apiFetch<EmailItem[]>("/api/v1/emails"),
      apiFetch<ApprovalRow[]>("/api/v1/approvals"),
    ])
      .then(([em, ap]) => {
        setEmails(em);
        setApprovals(ap.filter((a) => a.action_type === "send_email"));
      })
      .catch((err) => {
        if (err instanceof AuthRequiredError) setNeedsAuth(true);
      });
  }

  useEffect(() => {
    load();
  }, []);

  async function syncInbox() {
    setSyncing(true);
    setSyncMsg("");
    try {
      const res = await apiFetch<{
        configured: boolean;
        account?: string;
        unread_count: number;
        synced_new: number;
      }>("/api/v1/emails/sync", { method: "POST" });
      if (!res.configured) {
        setSyncMsg("Set AWF_EMAIL_ADDRESS and AWF_EMAIL_APP_PASSWORD in .env and restart backend.");
      } else {
        setSyncMsg(
          `Synced ${res.account}: ${res.unread_count} unread mail(s), ${res.synced_new} new stored.`
        );
      }
      load();
    } catch (err) {
      setSyncMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSyncing(false);
    }
  }

  return (
    <AppShell title="Email Department (IMAP Sync & Approval-Gated SMTP)">
      {needsAuth && (
        <div className="flex items-center justify-between rounded-lg border border-blue-500/30 bg-blue-600/10 p-4 text-xs">
          <span>Sign in as Owner to sync Gmail and approve replies.</span>
          <Link href="/login" className="rounded bg-blue-600 px-3 py-1.5 font-medium text-white">
            Sign In
          </Link>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#1e2536] bg-[#111520] p-4 text-xs">
        <div>
          <div className="font-semibold text-white">Gmail Inbox Connection</div>
          <div className="text-[#8b95ad]">
            {syncMsg || "Uses AWF_EMAIL_ADDRESS + AWF_EMAIL_APP_PASSWORD from .env."}
          </div>
        </div>
        <button
          disabled={syncing}
          onClick={syncInbox}
          className="rounded bg-blue-600 px-3 py-1.5 font-medium text-white disabled:opacity-50"
        >
          {syncing ? "Syncing..." : "Sync Gmail Inbox"}
        </button>
      </div>

      {approvals.length > 0 && (
        <div className="space-y-2">
          <div className="text-xs font-semibold text-amber-300">Email Reply Approvals</div>
          {approvals.map((a) => (
            <ApprovalCard key={a.id} item={a} onDecided={load} />
          ))}
        </div>
      )}

      <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 text-xs space-y-2">
        <div className="font-semibold text-white">Synced Emails ({emails.length})</div>
        {emails.length === 0 ? (
          <div className="text-[#8b95ad]">No synced email records yet.</div>
        ) : (
          <div className="divide-y divide-[#1e2536]">
            {emails.map((em) => (
              <div key={em.id} className="py-2 flex flex-col gap-0.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-blue-300">{em.sender}</span>
                  <span className="font-mono text-[10px] text-[#8b95ad]">
                    {em.classification} | {em.priority}
                  </span>
                </div>
                <div className="text-[#cbd5e1]">{em.subject}</div>
              </div>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
