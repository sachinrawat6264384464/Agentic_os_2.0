import { LiveResourcePage } from "@/components/LiveResourcePage";

export default function DepartmentsPage() {
  return (
    <LiveResourcePage
      title="Departments (Core + Dynamic)"
      endpoint="/api/v1/departments"
      emptyHint="No departments loaded yet."
    />
  );
}
