import { LiveResourcePage } from "@/components/LiveResourcePage";

export default function ExecutionsPage() {
  return (
    <LiveResourcePage
      title="Execution History & Traces"
      endpoint="/api/v1/tasks"
      emptyHint="No task executions recorded yet."
    />
  );
}
