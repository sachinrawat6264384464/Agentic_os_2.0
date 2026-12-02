"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { AuthRequiredError, apiFetch } from "@/lib/api";

interface DeptRow {
  key: string;
  name: string;
  description: string;
  is_dynamic: boolean;
  status: string;
}

export default function DepartmentsPage() {
  const [depts, setDepts] = useState<DeptRow[]>([]);
  const [needsAuth, setNeedsAuth] = useState(false);
  const [name, setName] = useState("");
  const [goal, setGoal] = useState("");
  const [msg, setMsg] = useState("");

  function load() {
    apiFetch<DeptRow[]>("/api/v1/departments")
      .then((d) => {
        setDepts(d);
        setNeedsAuth(false);
      })
      .catch((e) => {
        if (e instanceof AuthRequiredError) setNeedsAuth(true);
      });
  }

  useEffect(() => {
    load();
  }, []);

  async function propose(e: React.FormEvent) {
    e.preventDefault();
    setMsg("");
    try {
      const res = await apiFetch<{ department_key: string; approval_id: string }>(
        "/api/v1/departments/propose",
        {
          method: "POST",
          body: JSON.stringify({ department_name: name, goal_description: goal }),
        }
      );
      setName("");
      setGoal("");
      setMsg(`Proposed '${res.department_key}'. Approve on /security (Approval ID: ${res.approval_id}).`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <AppShell title="Departments (Core + Dynamic)">
      {needsAuth && (
        <div className="flex items-center justify-between rounded-lg border border-blue-500/30 bg-blue-600/10 p-4 text-xs">
          <span>Sign in to view and propose departments.</span>
          <Link href="/login" className="rounded bg-blue-600 px-3 py-1.5 text-white">
            Sign In
          </Link>
        </div>
      )}

      <form onSubmit={propose} className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-2 text-xs">
        <div className="font-semibold text-blue-300">Propose Dynamic Department (Owner-Approval Gated)</div>
        <div className="flex flex-wrap gap-2">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Department name (e.g. Social Media)"
            className="rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5 outline-none"
          />
          <input
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
            placeholder="Responsibilities & channels..."
            className="flex-1 min-w-48 rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5 outline-none"
          />
          <button type="submit" className="rounded bg-blue-600 px-3 py-1.5 text-white">
            Propose
          </button>
        </div>
        {msg && <div className="text-emerald-300">{msg}</div>}
      </form>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
        {depts.map((d) => (
          <div key={d.key} className="rounded-lg border border-[#1e2536] bg-[#111520] p-4">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-blue-300">{d.name}</span>
              <span className="rounded bg-slate-800 px-2 py-0.5">{d.status}</span>
            </div>
            <div className="mt-1 text-[#8b95ad]">{d.description}</div>
          </div>
        ))}
      </div>
    </AppShell>
  );
}
