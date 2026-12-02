import { LiveResourcePage } from "@/components/LiveResourcePage";

export default function SkillsPage() {
  return (
    <LiveResourcePage
      title="Skills Registry (23 Baseline + Quarantined)"
      endpoint="/api/v1/skills"
      emptyHint="No skills registered yet."
    />
  );
}
