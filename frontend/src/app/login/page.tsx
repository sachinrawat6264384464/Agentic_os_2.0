"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch, setAuthToken } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("owner@agenticos.local");
  const [password, setPassword] = useState("");
  const [mode, setMode] = useState<"login" | "register">("login");
  const [err, setErr] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setErr("");
    try {
      if (mode === "register") {
        await apiFetch("/api/v1/auth/register", {
          method: "POST",
          body: JSON.stringify({ email, password }),
        });
      }
      const res = await apiFetch<{ access_token: string }>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setAuthToken(res.access_token);
      router.push("/dashboard");
    } catch (e) {
      setErr(String(e));
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#090b10] p-4">
      <form
        onSubmit={submit}
        className="w-full max-w-sm space-y-4 rounded-xl border border-[#1e2536] bg-[#111520] p-6 text-xs"
      >
        <h1 className="text-base font-semibold text-blue-300">Agentic_os 2.0 — Owner Auth</h1>
        {err && <div className="rounded bg-red-600/20 p-2 text-red-300">{err}</div>}
        <input
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="Email"
          className="w-full rounded border border-[#1e2536] bg-[#0d1018] px-3 py-2"
        />
        <input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Password (min 8 chars)"
          className="w-full rounded border border-[#1e2536] bg-[#0d1018] px-3 py-2"
        />
        <button type="submit" className="w-full rounded bg-blue-600 py-2 font-medium text-white">
          {mode === "login" ? "Sign In" : "Register Owner & Sign In"}
        </button>
        <button
          type="button"
          onClick={() => setMode(mode === "login" ? "register" : "login")}
          className="w-full text-[#8b95ad] hover:text-white"
        >
          {mode === "login" ? "First time? Register Owner" : "Already registered? Sign In"}
        </button>
      </form>
    </div>
  );
}
