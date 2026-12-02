import { LiveResourcePage } from "@/components/LiveResourcePage";

export default function ResearchPage() {
  return (
    <LiveResourcePage
      title="Research Reports"
      endpoint="/api/v1/research"
      emptyHint="No research reports generated yet."
    />
  );
}
