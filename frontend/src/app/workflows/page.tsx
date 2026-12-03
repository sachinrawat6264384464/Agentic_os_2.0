"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { AuthRequiredError, apiFetch } from "@/lib/api";

export default function WorkflowsPage() {
  const [runs, setRuns] = useState<unknown[]>([]);
  const [needsAuth, setNeedsAuth] = useState(false);
  const [path, setPath] = useState("mgr/classify");
  const [payloadText, setPayloadText] = useState('{"description": "Audit SEO links"}');
  const [out, setOut] = useState("");

  function load() {
    apiFetch<unknown[]>("/api/v1/workflows")
      .then((d) => {
        setRuns(d);
        setNeedsAuth(false);
      })
      .catch((e) => {
        if (e instanceof AuthRequiredError) setNeedsAuth(true);
      });
  }

  useEffect(() => {
    load();
  }, []);

  async function trigger(e: React.FormEvent) {
    e.preventDefault();
    setOut("");
    try {
      const parsed = JSON.parse(payloadText) as Record<string, unknown>;
      const res = await apiFetch<unknown>("/api/v1/workflows/trigger", {
        method: "POST",
        body: JSON.stringify({
          webhook_path: path,
          idempotency_key: `ui-${Date.now()}`,
          payload: parsed,
        }),
      });
      setOut(JSON.stringify(res, null, 2));
      load();
    } catch (err) {
      setOut(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <AppShell title="n8n Workflow Executions">
      {needsAuth && (
        <div className="flex items-center justify-between rounded-lg border border-blue-500/30 bg-blue-600/10 p-4 text-xs">
          <span>Sign in to view and trigger n8n workflows.</span>
          <Link href="/login" className="rounded bg-blue-600 px-3 py-1.5 text-white">
            Sign In
          </Link>
        </div>
      )}

      <form onSubmit={trigger} className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2 text-xs">
        <div className="flex items-center justify-between">
          <span className="font-semibold text-blue-300">Trigger n8n Webhook (HMAC Signed)</span>
          <a
            href="http://localhost:15678"
            target="_blank"
            rel="noreferrer"
            className="text-blue-400 underline"
          >
            Open n8n UI (:15678)
          </a>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => {
              setPath("mgr/classify");
              setPayloadText('{"description": "Audit SEO links"}');
            }}
            className="rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1 text-[#cbd5e1] hover:border-blue-500"
          >
            WF-MGR-02 (Classify)
          </button>
          <button
            type="button"
            onClick={() => {
              setPath("eml/sync");
              setPayloadText("{}");
            }}
            className="rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1 text-[#cbd5e1] hover:border-blue-500"
          >
            WF-EML-01 (Gmail Sync)
          </button>
          <button
            type="button"
            onClick={() => {
              setPath("li/draft");
              setPayloadText('{"topic": "Agentic AI workflows in 2026"}');
            }}
            className="rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1 text-[#cbd5e1] hover:border-blue-500"
          >
            WF-LI-01 (LinkedIn Draft)
          </button>
        </div>
        <div className="flex flex-wrap gap-2">
          <input
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder="Webhook path (e.g. mgr/classify)"
            className="rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5 outline-none"
          />
          <input
            value={payloadText}
            onChange={(e) => setPayloadText(e.target.value)}
            className="flex-1 min-w-48 font-mono rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5 outline-none"
          />
          <button type="submit" className="rounded bg-blue-600 px-3 py-1.5 text-white">
            Trigger
          </button>
        </div>
        {out && <pre className="overflow-x-auto rounded bg-[#0d1018] p-2 text-[#cbd5e1]">{out}</pre>}
      </form>

      {runs.length === 0 && !needsAuth ? (
        <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 text-xs text-[#8b95ad]">
          No n8n workflow callbacks recorded yet. Open n8n at http://localhost:15678.
        </div>
      ) : (
        <pre className="overflow-x-auto rounded border border-[#1e2536] bg-[#111520] p-3 text-xs">
          {JSON.stringify(runs, null, 2)}
        </pre>
      )}
    </AppShell>
  );
}
