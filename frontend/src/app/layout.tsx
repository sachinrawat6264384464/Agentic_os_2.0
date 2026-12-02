import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Agentic_os_2.0 — Personal AI Workforce",
  description: "Local-first multi-agent operating system powered by Ollama, LangGraph, and n8n",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark" suppressHydrationWarning>
      <body className="min-h-screen antialiased" suppressHydrationWarning>
        {children}
      </body>
    </html>
  );
}
