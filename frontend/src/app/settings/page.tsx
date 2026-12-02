import { AppShell } from "@/components/AppShell";

export default function SettingsPage() {
  return (
    <AppShell title="System Settings (8 GB RAM Profile)">
      <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2 text-xs text-[#cbd5e1]">
        <div>LLM Provider: Ollama (qwen2.5:3b + nomic-embed-text)</div>
        <div>Concurrency Cap: MAX_CONCURRENT_LOCAL_LLM_CALLS = 1</div>
        <div>WSL2 Cap: 3 GB RAM / 4 Processors</div>
        <div>Voice Storage: Disabled by default (in-memory STT only)</div>
        <div>External Sends: Strictly Owner-approval gated (SHA-256 payload_hash)</div>
      </div>
    </AppShell>
  );
}
