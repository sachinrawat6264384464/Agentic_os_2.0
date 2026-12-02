import { AppShell } from "@/components/AppShell";

export default function IntegrationsPage() {
  const integrations = [
    { name: "Host Ollama", endpoint: "http://localhost:11434", status: "Primary Local LLM" },
    { name: "Local PostgreSQL 13", endpoint: "localhost:5432/awf", status: "Primary DB + Checkpointer" },
    { name: "n8n Automation", endpoint: "http://localhost:15678", status: "HMAC Webhooks" },
    { name: "Redis 7", endpoint: "localhost:16379", status: "Queue, Locks, PubSub" },
    { name: "Qdrant", endpoint: "localhost:16333", status: "Vector Store" },
    { name: "Gmail & WhatsApp Cloud API", endpoint: "Configured in n8n Credentials", status: "Approval-Gated" },
  ];

  return (
    <AppShell title="Integrations & Services">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
        {integrations.map((i) => (
          <div key={i.name} className="rounded-lg border border-[#1e2536] bg-[#111520] p-4">
            <div className="font-semibold text-blue-300">{i.name}</div>
            <div className="mt-1 font-mono text-[#8b95ad]">{i.endpoint}</div>
            <div className="mt-2 text-emerald-300">{i.status}</div>
          </div>
        ))}
      </div>
    </AppShell>
  );
}
