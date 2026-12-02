import { LiveResourcePage } from "@/components/LiveResourcePage";

export default function WhatsAppPage() {
  return (
    <LiveResourcePage
      title="WhatsApp Department (Cloud API + Approval-Gated)"
      endpoint="/api/v1/whatsapp"
      emptyHint="No WhatsApp Cloud API messages recorded yet."
    />
  );
}
