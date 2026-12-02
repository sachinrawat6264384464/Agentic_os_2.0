import { LiveResourcePage } from "@/components/LiveResourcePage";

export default function KnowledgePage() {
  return (
    <LiveResourcePage
      title="Knowledge Base (Qdrant + PostgreSQL)"
      endpoint="/api/v1/memory/search?q="
      emptyHint="No knowledge records indexed yet."
    />
  );
}
