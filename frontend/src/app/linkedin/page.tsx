"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { ApprovalCard, ApprovalRow } from "@/components/ApprovalCard";
import { AuthRequiredError, apiFetch } from "@/lib/api";

interface LinkedInItem {
  id: string;
  topic: string;
  post_type: string;
  status: string;
  post_urn?: string | null;
  impressions: number;
  likes: number;
  comments: number;
  content: string;
  created_at: string;
}

export default function LinkedInPage() {
  const [posts, setPosts] = useState<LinkedInItem[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRow[]>([]);
  const [prompt, setPrompt] = useState("");
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [needsAuth, setNeedsAuth] = useState(false);

  function load() {
    Promise.all([
      apiFetch<LinkedInItem[]>("/api/v1/linkedin"),
      apiFetch<ApprovalRow[]>("/api/v1/approvals"),
    ])
      .then(([li, ap]) => {
        setPosts(li);
        setApprovals(ap.filter((a) => a.action_type === "publish_linkedin_post"));
      })
      .catch((err) => {
        if (err instanceof AuthRequiredError) setNeedsAuth(true);
      });
  }

  useEffect(() => {
    load();
  }, []);

  async function askLinkedInAgent(e: React.FormEvent) {
    e.preventDefault();
    if (!prompt.trim()) return;
    setBusy(true);
    setReply("");
    try {
      const res = await apiFetch<{ reply: string; department: string; status: string }>("/api/v1/chat", {
        method: "POST",
        body: JSON.stringify({ message: `LinkedIn: ${prompt}` }),
      });
      setReply(res.reply);
      setPrompt("");
      load();
    } catch (err) {
      setReply(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell title="LinkedIn Growth & Content Agent (Approval-Gated)">
      {needsAuth && (
        <div className="flex items-center justify-between rounded-lg border border-blue-500/30 bg-blue-600/10 p-4 text-xs">
          <span>Sign in to draft LinkedIn posts, view trends, and approve publishing.</span>
          <Link href="/login" className="rounded bg-blue-600 px-3 py-1.5 font-medium text-white">
            Sign In
          </Link>
        </div>
      )}

      <form onSubmit={askLinkedInAgent} className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2 text-xs">
        <div className="font-semibold text-white">Ask LinkedIn Agent (Draft Post / Tech Trends / Analytics)</div>
        <div className="flex gap-2">
          <input
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="e.g. AI Agents 2026 trends pe LinkedIn post likho OR latest tech trends batao"
            className="flex-1 rounded border border-[#1e2536] bg-[#0d1018] px-3 py-1.5 outline-none"
          />
          <button
            disabled={busy}
            type="submit"
            className="rounded bg-blue-600 px-3 py-1.5 font-medium text-white disabled:opacity-50"
          >
            {busy ? "Running..." : "Run"}
          </button>
        </div>
        {reply && (
          <pre className="whitespace-pre-wrap rounded border border-[#1e2536] bg-[#0b0e15] p-3 text-[#cbd5e1]">
            {reply}
          </pre>
        )}
      </form>

      {approvals.length > 0 && (
        <div className="space-y-2">
          <div className="text-xs font-semibold text-amber-300">LinkedIn Publish Approvals</div>
          {approvals.map((a) => (
            <ApprovalCard key={a.id} item={a} onDecided={load} />
          ))}
        </div>
      )}

      <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 text-xs space-y-2">
        <div className="font-semibold text-white">LinkedIn Drafts & Published Posts ({posts.length})</div>
        {posts.length === 0 ? (
          <div className="text-[#8b95ad]">No LinkedIn posts yet. Draft one above or via Manager Chat.</div>
        ) : (
          <div className="space-y-3">
            {posts.map((p) => (
              <div key={p.id} className="rounded border border-[#1e2536] bg-[#0d1018] p-3 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-blue-300">{p.topic || "Untitled Post"}</span>
                  <span className="font-mono text-[10px] text-[#8b95ad]">
                    {p.status} | likes={p.likes} | comments={p.comments}
                  </span>
                </div>
                <div className="whitespace-pre-wrap text-[#cbd5e1]">{p.content}</div>
              </div>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
