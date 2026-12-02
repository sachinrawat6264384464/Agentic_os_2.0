"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { AlertOctagon, Menu, X } from "lucide-react";
import { apiFetch } from "@/lib/api";

const NAV_ITEMS = [
  ["/dashboard", "Dashboard"],
  ["/chat", "Manager Chat"],
  ["/voice", "Voice"],
  ["/huddle", "Daily Huddle"],
  ["/tasks", "Tasks"],
  ["/agents", "Agents (9+)"],
  ["/departments", "Departments"],
  ["/skills", "Skills"],
  ["/workflows", "n8n Workflows"],
  ["/executions", "Executions"],
  ["/monitoring", "Monitoring"],
  ["/email", "Email"],
  ["/whatsapp", "WhatsApp"],
  ["/research", "Research"],
  ["/seo", "SEO"],
  ["/knowledge", "Knowledge"],
  ["/memory", "Memory"],
  ["/integrations", "Integrations"],
  ["/security", "Security"],
  ["/settings", "Settings"],
] as const;

export function AppShell({ title, children }: { title: string; children: React.ReactNode }) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);

  async function handleEmergencyStop() {
    if (!window.confirm("Pause all agents and cancel active tasks?")) return;
    await apiFetch("/api/v1/governance/emergency-stop", { method: "POST" });
    window.location.reload();
  }

  const navContent = (
    <div className="flex h-full flex-col justify-between">
      <div>
        <div className="mb-4 flex items-center justify-between">
          <span className="font-semibold tracking-tight text-sm text-blue-400">AGENTIC_OS 2.0</span>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="md:hidden text-[#8b95ad] hover:text-white"
            aria-label="Close menu"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <nav className="space-y-1 text-xs">
          {NAV_ITEMS.map(([href, label]) => {
            const active = pathname === href;
            return (
              <Link
                key={href}
                href={href}
                onClick={() => setMobileOpen(false)}
                className={`block rounded px-2.5 py-1.5 transition ${
                  active ? "bg-blue-600/20 text-blue-300" : "text-[#8b95ad] hover:bg-[#161b29]"
                }`}
              >
                {label}
              </Link>
            );
          })}
        </nav>
      </div>
      <button
        onClick={handleEmergencyStop}
        className="mt-4 flex items-center justify-center gap-1.5 rounded bg-red-600/20 border border-red-500/40 px-2.5 py-2 text-xs text-red-300 hover:bg-red-600/30"
      >
        <AlertOctagon className="h-3.5 w-3.5" />
        Emergency Stop
      </button>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[#090b10] text-[#e6ebf5]">
      <aside className="hidden md:block w-56 shrink-0 border-r border-[#1e2536] bg-[#0d1018] p-4">
        {navContent}
      </aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div className="w-60 bg-[#0d1018] border-r border-[#1e2536] p-4 overflow-y-auto">
            {navContent}
          </div>
          <div className="flex-1 bg-black/60" onClick={() => setMobileOpen(false)} />
        </div>
      )}
      <main className="flex-1 min-w-0 p-4 md:p-6 space-y-6">
        <header className="flex items-center justify-between gap-2 border-b border-[#1e2536] pb-3">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="md:hidden rounded border border-[#1e2536] p-1.5 text-[#8b95ad] hover:text-white"
              aria-label="Open menu"
            >
              <Menu className="h-4 w-4" />
            </button>
            <h1 className="truncate text-base md:text-lg font-semibold">{title}</h1>
          </div>
          <Link href="/login" className="shrink-0 text-xs text-[#8b95ad] hover:text-white">
            Auth / Switch
          </Link>
        </header>
        {children}
      </main>
    </div>
  );
}
