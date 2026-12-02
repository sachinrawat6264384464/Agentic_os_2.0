"use client";

import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { HuddleView } from "@/components/HuddleView";
import { apiFetch } from "@/lib/api";

interface HuddleData {
  report_date: string;
  snapshot: Record<string, unknown>;
  narrative: string;
}

export default function HuddlePage() {
  const [data, setData] = useState<HuddleData | null>(null);

  useEffect(() => {
    apiFetch<HuddleData>("/api/v1/huddle/today").then(setData).catch(() => {});
  }, []);

  return (
    <AppShell title="Daily AI Huddle">
      {data ? (
        <HuddleView reportDate={data.report_date} snapshot={data.snapshot} narrative={data.narrative} />
      ) : (
        <div className="text-xs text-[#8b95ad]">Sign in to load today&apos;s grounded huddle.</div>
      )}
    </AppShell>
  );
}
