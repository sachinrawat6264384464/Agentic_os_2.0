"use client";

import { useState } from "react";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function SeoPage() {
  const [url, setUrl] = useState("https://example.com");
  const [html, setHtml] = useState("<html><head><title>Example</title></head><body><h1>Hello</h1></body></html>");
  const [kwSeeds, setKwSeeds] = useState("local ai agents, n8n ollama automation");
  const [result, setResult] = useState("");

  async function runSeo(e: React.FormEvent) {
    e.preventDefault();
    const res = await apiFetch<unknown>("/api/v1/seo/audit", {
      method: "POST",
      body: JSON.stringify({ url, html }),
    });
    setResult(JSON.stringify(res, null, 2));
  }

  async function runKeywords(e: React.FormEvent) {
    e.preventDefault();
    const seeds = kwSeeds.split(",").map((s) => s.trim()).filter(Boolean);
    const res = await apiFetch<unknown>("/api/v1/keyword/analyze", {
      method: "POST",
      body: JSON.stringify({ seeds }),
    });
    setResult(JSON.stringify(res, null, 2));
  }

  return (
    <AppShell title="SEO & Keyword Intelligence">
      <form onSubmit={runSeo} className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2 text-xs">
        <div className="font-semibold text-blue-300">Run On-Page & GEO/AEO Audit</div>
        <input
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          className="w-full rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5 outline-none"
        />
        <textarea
          value={html}
          onChange={(e) => setHtml(e.target.value)}
          rows={3}
          className="w-full font-mono rounded border border-[#1e2536] bg-[#0d1018] p-2 outline-none"
        />
        <button type="submit" className="rounded bg-blue-600 px-3 py-1.5 text-white">
          Run SEO Audit
        </button>
      </form>

      <form onSubmit={runKeywords} className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2 text-xs">
        <div className="font-semibold text-blue-300">Keyword Intent Analyzer (Zero Fabricated Volumes)</div>
        <div className="flex gap-2">
          <input
            value={kwSeeds}
            onChange={(e) => setKwSeeds(e.target.value)}
            className="flex-1 rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5 outline-none"
          />
          <button type="submit" className="rounded bg-emerald-600 px-3 py-1.5 text-white">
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
