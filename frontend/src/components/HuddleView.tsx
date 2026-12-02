"use client";

export function HuddleView({
  reportDate,
  snapshot,
  narrative,
}: {
  reportDate: string;
  snapshot: Record<string, unknown>;
  narrative: string;
}) {
  return (
    <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-3">
      <div className="text-sm font-semibold text-blue-300">Daily AI Huddle — {reportDate}</div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2 text-xs">
        {Object.entries(snapshot).map(([k, v]) => (
          <div key={k} className="rounded border border-[#1e2536] bg-[#0d1018] p-2">
            <div className="text-[#8b95ad]">{k}</div>
            <div className="mt-1 font-semibold">{String(v)}</div>
          </div>
        ))}
      </div>
      <pre className="whitespace-pre-wrap rounded bg-[#0d1018] p-3 text-xs text-[#cbd5e1]">{narrative}</pre>
    </div>
  );
}
