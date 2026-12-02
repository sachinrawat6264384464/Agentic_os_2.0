"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { AuthRequiredError, apiFetch } from "@/lib/api";

interface SkillRow {
  id?: string;
  name: string;
  description: string;
  status?: string;
  score?: number;
}

export default function SkillsPage() {
  const [skills, setSkills] = useState<SkillRow[]>([]);
  const [query, setQuery] = useState("");
  const [needsAuth, setNeedsAuth] = useState(false);

  useEffect(() => {
    apiFetch<SkillRow[]>("/api/v1/skills")
      .then(setSkills)
      .catch((e) => {
        if (e instanceof AuthRequiredError) setNeedsAuth(true);
      });
  }, []);

  async function search(e: React.FormEvent) {
    e.preventDefault();
    const path = query.trim()
      ? `/api/v1/skills/search?q=${encodeURIComponent(query)}`
      : "/api/v1/skills";
    const data = await apiFetch<SkillRow[]>(path);
    setSkills(data);
  }

  return (
    <AppShell title="Skills Registry (23 Baseline + Quarantined)">
      {needsAuth && (
        <div className="flex items-center justify-between rounded-lg border border-blue-500/30 bg-blue-600/10 p-4 text-xs">
          <span>Sign in to search and manage registered skills.</span>
          <Link href="/login" className="rounded bg-blue-600 px-3 py-1.5 text-white">
            Sign In
          </Link>
        </div>
      )}
      <form onSubmit={search} className="flex gap-2 text-xs">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search skills (e.g. seo, email, research)..."
          className="flex-1 rounded border border-[#1e2536] bg-[#111520] px-3 py-2 outline-none"
        />
        <button type="submit" className="rounded bg-blue-600 px-4 py-2 text-white">
          Search
        </button>
      </form>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
        {skills.map((s) => (
          <div key={s.name} className="rounded border border-[#1e2536] bg-[#111520] p-3">
            <div className="font-mono text-blue-300">{s.name}</div>
            <div className="mt-1 text-[#8b95ad]">{s.description}</div>
          </div>
        ))}
      </div>
    </AppShell>
  );
}
