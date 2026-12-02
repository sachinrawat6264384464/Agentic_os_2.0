"use client";

import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { TaskRow, TaskTree } from "@/components/TaskTree";
import { apiFetch } from "@/lib/api";

export default function TasksPage() {
  const [tasks, setTasks] = useState<TaskRow[]>([]);

  function load() {
    apiFetch<TaskRow[]>("/api/v1/tasks").then(setTasks).catch(() => {});
  }

  useEffect(() => {
    load();
  }, []);

  return (
    <AppShell title="Task Queue & Dependencies">
      <TaskTree tasks={tasks} onUpdated={load} />
    </AppShell>
  );
}
