import { LiveResourcePage } from "@/components/LiveResourcePage";

export default function AgentsPage() {
  return (
    <LiveResourcePage
      title="AI Workforce Agents (Manager + 8 Depts)"
      endpoint="/api/v1/agents"
      emptyHint="No agents loaded yet."
    />
  );
}
