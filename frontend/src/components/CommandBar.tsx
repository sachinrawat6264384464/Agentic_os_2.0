"use client";

import { useState } from "react";
import { Send } from "lucide-react";
import { apiFetch } from "@/lib/api";

export function CommandBar({ onResult }: { onResult?: (reply: string) => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    try {
      const res = await apiFetch<{ reply: string }>("/api/v1/chat", {
        method: "POST",
        body: JSON.stringify({ message: text }),
      });
      setText("");
      onResult?.(res.reply);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex gap-2 rounded-lg border border-[#1e2536] bg-[#111520] p-2">
      <input
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Command Central Manager (Hindi / Hinglish / English)..."
        className="flex-1 bg-transparent px-2 text-sm outline-none"
      />
      <button
        type="submit"
        disabled={busy}
        className="flex items-center gap-1 rounded bg-blue-600 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
      >
        <Send className="h-3.5 w-3.5" />
        {busy ? "Running..." : "Send"}
      </button>
    </form>
  );
}
