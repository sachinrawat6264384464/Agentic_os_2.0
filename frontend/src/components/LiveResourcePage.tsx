"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AuthRequiredError, apiFetch } from "@/lib/api";
import { AppShell } from "@/components/AppShell";

export function LiveResourcePage({
  title,
  endpoint,
  emptyHint,
}: {
  title: string;
  endpoint: string;
  emptyHint: string;
}) {
  const [items, setItems] = useState<unknown[]>([]);
  const [needsAuth, setNeedsAuth] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch<unknown[]>(endpoint)
      .then((data) => {
        setItems(data);
        setNeedsAuth(false);
      })
      .catch((e) => {
        if (e instanceof AuthRequiredError) {
          setNeedsAuth(true);
        } else {
          setError(String(e));
        }
      });
  }, [endpoint]);

  return (
    <AppShell title={title}>
      {needsAuth && (
        <div className="flex items-center justify-between rounded-lg border border-blue-500/30 bg-blue-600/10 p-4 text-xs">
          <span>Sign in to view live records from your Personal AI Workforce.</span>
          <Link href="/login" className="rounded bg-blue-600 px-3 py-1.5 font-medium text-white">
            Sign In
          </Link>
        </div>
      )}
      {error && <div className="rounded border border-red-500/30 p-3 text-xs text-red-300">{error}</div>}
      {!needsAuth && items.length === 0 ? (
        <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 text-xs text-[#8b95ad]">
          {emptyHint}
        </div>
      ) : (
        <div className="space-y-2">
          {items.map((item, idx) => (
            <pre
              key={idx}
              className="overflow-x-auto rounded border border-[#1e2536] bg-[#111520] p-3 text-xs text-[#cbd5e1]"
            >
              {JSON.stringify(item, null, 2)}
            </pre>
          ))}
        </div>
      )}
    </AppShell>
  );
}
