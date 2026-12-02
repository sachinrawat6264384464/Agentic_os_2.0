"use client";

import { useRef, useState } from "react";
import { Mic, Square } from "lucide-react";
import { WS_BASE, getAuthToken } from "@/lib/api";

export function VoiceRecorder() {
  const [recording, setRecording] = useState(false);
  const [log, setLog] = useState<string[]>([]);
  const wsRef = useRef<WebSocket | null>(null);
  const [textInput, setTextInput] = useState("");

  function connect() {
    const ws = new WebSocket(`${WS_BASE}/api/v1/ws/voice?token=${encodeURIComponent(getAuthToken())}`);
    ws.onmessage = (ev) => setLog((prev) => [...prev, ev.data]);
    wsRef.current = ws;
    return ws;
  }

  function toggleRecord() {
    if (!recording) {
      if (!wsRef.current) connect();
      setRecording(true);
    } else {
      setRecording(false);
    }
  }

  function sendVoicePrompt() {
    const ws = wsRef.current || connect();
    const send = () => ws.send(JSON.stringify({ type: "voice.text", text: textInput }));
    if (ws.readyState === WebSocket.OPEN) send();
    else ws.onopen = send;
    setTextInput("");
  }

  function bargeIn() {
    wsRef.current?.send(JSON.stringify({ type: "barge_in.cancel" }));
  }

  return (
    <div className="rounded-lg border border-[#1e2536] bg-[#111520] p-4 space-y-3 text-xs">
      <div className="flex items-center gap-3">
        <button
          onClick={toggleRecord}
          className={`flex items-center gap-1.5 rounded px-3 py-2 font-medium ${
            recording ? "bg-red-600 text-white" : "bg-blue-600 text-white"
          }`}
        >
          {recording ? <Square className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5" />}
          {recording ? "Recording ON (No Audio Saved)" : "Push to Talk"}
        </button>
        <button onClick={bargeIn} className="rounded border border-amber-500/40 px-3 py-2 text-amber-300">
          Barge-In / Stop TTS
        </button>
      </div>
      <div className="flex gap-2">
        <input
          value={textInput}
          onChange={(e) => setTextInput(e.target.value)}
          placeholder="Test voice transcript (e.g. Aaj meri company mein kya hua?)"
          className="flex-1 rounded border border-[#1e2536] bg-[#0d1018] px-2.5 py-1.5 outline-none"
        />
        <button onClick={sendVoicePrompt} className="rounded bg-emerald-600 px-3 py-1.5 text-white">
          Send Turn
        </button>
      </div>
      <div className="space-y-1">
        {log.map((l, i) => (
          <div key={i} className="font-mono text-[11px] text-[#8b95ad]">
            {l}
          </div>
        ))}
      </div>
    </div>
  );
}
