"use client";

import { useState } from "react";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function SeoPage() {
  const [url, setUrl] = useState("");
  const [kwSeeds, setKwSeeds] = useState("");
  const [result, setResult] = useState("");
  const [busy, setBusy] = useState(false);

  async function runSeo(e: React.FormEvent) {
    e.preventDefault();
    if (!url.trim() || busy) return;
    setBusy(true);
    try {
      const res = await apiFetch<unknown>("/api/v1/seo/audit", {
        method: "POST",
        body: JSON.stringify({ url: url.trim() }),
      });
      setResult(JSON.stringify(res, null, 2));
    } catch (err) {
      setResult(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function runKeywords(e: React.FormEvent) {
    e.preventDefault();
    const seeds = kwSeeds.split(",").map((s) => s.trim()).filter(Boolean);
    if (seeds.length === 0 || busy) return;
    setBusy(true);
    try {
      const res = await apiFetch<unknown>("/api/v1/keyword/analyze", {
        method: "POST",
        body: JSON.stringify({ seeds }),
      });
      setResult(JSON.stringify(res, null, 2));
    } catch (err) {
      setResult(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell title="SEO & Keyword Intelligence">
      <form onSubmit={runSeo} className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2 text-xs">
        <div className="font-semibold text-blue-300">Live Website SEO & GEO/AEO Crawl (robots.txt Respected)</div>
        <div className="flex gap-2">
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="Enter live public URL (e.g. https://ollama.com)"
            className="flex-1 rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5 outline-none"
          />
          <button type="submit" disabled={busy} className="rounded bg-blue-600 px-3 py-1.5 text-white disabled:opacity-50">
            {busy ? "Crawling..." : "Run Live Audit"}
          </button>
        </div>
      </form>

      <form onSubmit={runKeywords} className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2 text-xs">
        <div className="font-semibold text-blue-300">Keyword Intent Analyzer (Returns &quot;unavailable&quot; Without Provider Key)</div>
        <div className="flex gap-2">
          <input
            value={kwSeeds}
            onChange={(e) => setKwSeeds(e.target.value)}
            placeholder="Comma-separated keywords..."
            className="flex-1 rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5 outline-none"
          />
          <button type="submit" disabled={busy} className="rounded bg-emerald-600 px-3 py-1.5 text-white disabled:opacity-50">
            Analyze Keywords
          </button>
        </div>
      </form>

      {result && (
        <pre className="overflow-x-auto rounded border border-[#1e2536] bg-[#111520] p-3 text-xs text-[#cbd5e1]">
          {result}
        </pre>
      )}
    </AppShell>
  );
}
