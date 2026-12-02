"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { AuthRequiredError, apiFetch } from "@/lib/api";

interface MemoryItem {
  id: string;
  collection: string;
  department: string;
  trust_level: string;
  summary: string;
}

export function MemoryManagerView({
  title,
  collection,
}: {
  title: string;
  collection: "knowledge" | "memory_episodic";
}) {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [needsAuth, setNeedsAuth] = useState(false);
  const [query, setQuery] = useState("");
  const [content, setContent] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  const load = useCallback(
    (qText = "") => {
      apiFetch<MemoryItem[]>(`/api/v1/memory/search?q=${encodeURIComponent(qText)}`)
        .then((data) => {
          setItems(data);
          setNeedsAuth(false);
        })
        .catch((e) => {
          if (e instanceof AuthRequiredError) setNeedsAuth(true);
        });
    },
    []
  );

  useEffect(() => {
    load("");
  }, [load]);

  async function addNote(e: React.FormEvent) {
    e.preventDefault();
    if (!content.trim()) return;
    setStatusMsg("");
    try {
      await apiFetch("/api/v1/memory", {
        method: "POST",
        body: JSON.stringify({ collection, content, trust_level: "owner_verified" }),
      });
      setContent("");
      setStatusMsg("Saved memory record.");
      load(query);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : String(err));
    }
  }

  async function remove(id: string) {
    await apiFetch(`/api/v1/memory/${id}`, { method: "DELETE" });
    load(query);
  }

  return (
    <AppShell title={title}>
      {needsAuth && (
        <div className="flex items-center justify-between rounded-lg border border-blue-500/30 bg-blue-600/10 p-4 text-xs">
          <span>Sign in to view, add, or delete memory & knowledge records.</span>
          <Link href="/login" className="rounded bg-blue-600 px-3 py-1.5 text-white">
            Sign In
          </Link>
        </div>
      )}

      <form onSubmit={addNote} className="flex flex-wrap gap-2 rounded-lg border border-[#1e2536] bg-[#111520] p-3 text-xs">
        <input
          value={content}
          onChange={(e) => setContent(e.target.value)}
          placeholder="Add verified note or company knowledge..."
          className="flex-1 min-w-48 bg-transparent px-2 py-1 outline-none"
        />
        <button type="submit" className="rounded bg-blue-600 px-3 py-1.5 text-white">
          Save Record
        </button>
      </form>

      <div className="flex gap-2 text-xs">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search memory..."
          className="flex-1 rounded border border-[#1e2536] bg-[#111520] px-3 py-1.5 outline-none"
        />
        <button onClick={() => load(query)} className="rounded bg-slate-800 px-3 py-1.5 hover:bg-slate-700">
          Filter
        </button>
      </div>

      {statusMsg && <div className="text-xs text-emerald-300">{statusMsg}</div>}

      <div className="space-y-2 text-xs">
        {items.length === 0 && !needsAuth ? (
          <div className="rounded border border-[#1e2536] bg-[#111520] p-4 text-[#8b95ad]">
            No records stored yet. Add one above.
          </div>
        ) : (
          items.map((item) => (
            <div
              key={item.id}
              className="flex items-start justify-between gap-3 rounded border border-[#1e2536] bg-[#111520] p-3"
            >
              <div>
                <div className="font-mono text-[11px] text-blue-300">
                  [{item.collection}] · {item.department} · {item.trust_level}
                </div>
                <div className="mt-1 text-[#cbd5e1]">{item.summary}</div>
              </div>
              <button
                onClick={() => remove(item.id)}
                className="rounded bg-red-600/20 px-2 py-1 text-red-300 hover:bg-red-600/30"
              >
                Delete
              </button>
            </div>
          ))
        )}
      </div>
    </AppShell>
  );
}
