"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch, setAuthToken } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mode, setMode] = useState<"login" | "register">("login");
  const [ownerExists, setOwnerExists] = useState<boolean | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    apiFetch<{ owner_registered: boolean }>("/api/v1/auth/status")
      .then((res) => {
        setOwnerExists(res.owner_registered);
        setMode(res.owner_registered ? "login" : "register");
      })
      .catch(() => {});
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setErr("");
    try {
      if (mode === "register") {
        await apiFetch("/api/v1/auth/register", {
          method: "POST",
          body: JSON.stringify({ email: email.trim(), password }),
        });
      }
      const res = await apiFetch<{ access_token: string }>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: email.trim(), password }),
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
        <h1 className="text-base font-semibold text-blue-300">
          {mode === "register" ? "Agentic_os 2.0 — Create Owner Account" : "Agentic_os 2.0 — Owner Sign In"}
        </h1>
        {mode === "register" && ownerExists === false && (
          <div className="rounded border border-blue-500/30 bg-blue-600/10 p-2 text-blue-200">
            No Owner account exists in PostgreSQL yet. Enter your real email and a password (min 8 chars) to initialize your workspace.
          </div>
        )}
        {err && <div className="rounded bg-red-600/20 p-2 text-red-300">{err}</div>}
        <input
          type="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="Your email address"
          className="w-full rounded border border-[#1e2536] bg-[#0d1018] px-3 py-2 outline-none"
        />
        <input
          type="password"
          required
          minLength={8}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Password (min 8 chars)"
          className="w-full rounded border border-[#1e2536] bg-[#0d1018] px-3 py-2 outline-none"
        />
        <button type="submit" className="w-full rounded bg-blue-600 py-2 font-medium text-white">
          {mode === "login" ? "Sign In" : "Create Owner Account & Sign In"}
        </button>
        {ownerExists && (
          <button
            type="button"
            onClick={() => setMode(mode === "login" ? "register" : "login")}
            className="w-full text-[#8b95ad] hover:text-white"
          >
            {mode === "login" ? "Need initial setup? Register Owner" : "Already registered? Sign In"}
          </button>
        )}
      </form>
    </div>
  );
}
