import { LiveResourcePage } from "@/components/LiveResourcePage";

export default function SeoPage() {
  return (
    <LiveResourcePage
      title="SEO & GEO/AEO Audits"
      endpoint="/api/v1/tasks?status_filter=completed"
      emptyHint="Run an SEO task from Chat to view results."
    />
  );
}
