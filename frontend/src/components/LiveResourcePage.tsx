"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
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
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch<unknown[]>(endpoint)
      .then(setItems)
      .catch((e) => setError(String(e)));
  }, [endpoint]);

  return (
    <AppShell title={title}>
      {error && <div className="rounded border border-red-500/30 p-3 text-xs text-red-300">{error}</div>}
      {items.length === 0 ? (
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
