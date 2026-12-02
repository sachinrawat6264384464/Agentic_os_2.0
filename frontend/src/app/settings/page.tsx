"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { AuthRequiredError, apiFetch } from "@/lib/api";

export default function SettingsPage() {
  const [status, setStatus] = useState<Record<string, unknown> | null>(null);
  const [needsAuth, setNeedsAuth] = useState(false);

  useEffect(() => {
    apiFetch<Record<string, unknown>>("/api/v1/system/status")
      .then(setStatus)
      .catch((e) => {
        if (e instanceof AuthRequiredError) setNeedsAuth(true);
      });
  }, []);

  return (
    <AppShell title="System Settings (8 GB RAM + Ollama Profile)">
      {needsAuth && (
        <div className="flex items-center justify-between rounded-lg border border-blue-500/30 bg-blue-600/10 p-4 text-xs">
          <span>Sign in to view live runtime configuration.</span>
          <Link href="/login" className="rounded bg-blue-600 px-3 py-1.5 text-white">
            Sign In
          </Link>
        </div>
      )}
      <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2 text-xs text-[#cbd5e1]">
        <div>LLM Provider: Host Ollama (Zero OpenAI/Cloud Key Required)</div>
        <div>Concurrency Cap: AWF_MAX_CONCURRENT_LOCAL_LLM_CALLS = 1</div>
        <div>Voice Storage: Disabled by default (in-memory STT only)</div>
        <div>External Sends: Strictly Owner-approval gated (SHA-256 payload_hash)</div>
      </div>
      {status && (
        <pre className="overflow-x-auto rounded border border-[#1e2536] bg-[#111520] p-4 text-xs text-[#cbd5e1]">
          {JSON.stringify(status, null, 2)}
        </pre>
      )}
    </AppShell>
  );
}
