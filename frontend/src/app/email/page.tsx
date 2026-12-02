import { LiveResourcePage } from "@/components/LiveResourcePage";

export default function EmailPage() {
  return (
    <LiveResourcePage
      title="Email Department (Approval-Gated)"
      endpoint="/api/v1/emails"
      emptyHint="No Gmail metadata records yet."
    />
  );
}
