import { LiveResourcePage } from "@/components/LiveResourcePage";

export default function WorkflowsPage() {
  return (
    <LiveResourcePage
      title="n8n Workflow Executions"
      endpoint="/api/v1/workflows"
      emptyHint="No n8n workflow callbacks recorded yet. Open n8n at http://localhost:15678."
    />
  );
}
