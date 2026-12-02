"use client";

import { useState } from "react";
import { AppShell } from "@/components/AppShell";
import { CommandBar } from "@/components/CommandBar";

export default function ChatPage() {
  const [messages, setMessages] = useState<Array<{ role: string; text: string }>>([]);

  return (
    <AppShell title="Manager Chat (Ollama + LangGraph)">
      <div className="space-y-3">
        {messages.map((m, idx) => (
          <div
            key={idx}
            className="rounded-lg border border-[#1e2536] bg-[#111520] p-3 text-xs whitespace-pre-wrap"
          >
            <span className={m.role === "You" ? "font-semibold text-emerald-300" : "font-semibold text-blue-300"}>
              {m.role}:{" "}
            </span>
            {m.text}
          </div>
        ))}
      </div>
      <CommandBar
        onResult={(reply, userMessage) =>
          setMessages((prev) => [
            ...prev,
            { role: "You", text: userMessage },
            { role: "Manager", text: reply },
          ])
        }
      />
    </AppShell>
  );
}
