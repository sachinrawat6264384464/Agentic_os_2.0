"use client";

export function MetricCard({ label, value, sub }: { label: string; value: string | number; sub?: string }) {
  return (
    <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4">
      <div className="text-xs text-[#8b95ad]">{label}</div>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
      {sub && <div className="mt-1 text-xs text-[#64708a]">{sub}</div>}
    </div>
  );
}
