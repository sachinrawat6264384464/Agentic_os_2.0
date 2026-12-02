import { LiveResourcePage } from "@/components/LiveResourcePage";

export default function MemoryPage() {
  return (
    <LiveResourcePage
      title="Episodic & Semantic Memory"
      endpoint="/api/v1/memory/search?q="
      emptyHint="No memory records stored yet."
    />
  );
}
