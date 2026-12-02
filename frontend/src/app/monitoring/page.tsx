import { LiveResourcePage } from "@/components/LiveResourcePage";

export default function MonitoringPage() {
  return (
    <LiveResourcePage
      title="LLM Usage & Latency Monitoring"
      endpoint="/api/v1/metrics/llm-usage"
      emptyHint="No Ollama / LLM inference usage recorded yet."
    />
  );
}
