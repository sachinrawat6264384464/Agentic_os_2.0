"use client";

import { AppShell } from "@/components/AppShell";
import { VoiceRecorder } from "@/components/VoiceRecorder";

export default function VoicePage() {
  return (
    <AppShell title="Two-Way Voice (Hindi / Hinglish / English)">
      <VoiceRecorder />
    </AppShell>
  );
}
