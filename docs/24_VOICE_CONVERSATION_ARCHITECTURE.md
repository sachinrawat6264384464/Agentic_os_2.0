# 24 — Advanced Voice Conversation Architecture (Hindi / Hinglish / English)

> **Implementation Status:** **Planned (Phase P8)** — Optimized for **8 GB RAM** CPU-only Windows host alongside Ollama. Zero voice audio recordings stored by default.

## 1. End-to-End Streaming Voice Pipeline

```mermaid
sequenceDiagram
    participant Browser as Next.js Mic (PTT / VAD)
    participant WS as FastAPI WS (/api/v1/voice/ws)
    participant STT as faster-whisper (small int8)
    participant Mgr as Manager Agent (Ollama)
    participant TTS as Piper TTS (OHF-Voice/piper1-gpl)

    Browser->>WS: session.start (mode=ptt|vad, session_id)
    Browser->>WS: binary PCM16 16kHz frames
    Note over Browser,WS: Visible recording indicator ON
    Browser->>WS: speech.end (or VAD silence detected)
    WS->>STT: Transcribe in-memory PCM buffer (auto/hi/en)
    STT-->>WS: transcript ("Aaj meri company mein kya hua?")
    WS-->>Browser: transcript.final
    WS->>Mgr: Run Manager with conversation_id context
    Mgr-->>WS: Sentence-chunked text response (Hinglish/English)
    loop Per sentence chunk
        WS->>TTS: Synthesize WAV chunk (hi_IN / en_US voice)
        TTS-->>WS: PCM/WAV audio bytes
        WS-->>Browser: audio.chunk (streamed playback)
    end
    Note over Browser,WS: Barge-in: user clicks Stop or speaks
    Browser->>WS: barge_in.cancel
    WS->>TTS: Abort stream + cancel pending Manager generation
```

## 2. Component Selection for 8 GB RAM

| Stage | Primary Local Component | RAM Footprint | Fallback (Optional) |
|---|---|---|---|
| **Capture & VAD** | Browser Web Audio API + Push-to-Talk (default); optional `silero-vad` ONNX (~2 MB) | Negligible | Push-to-talk only |
| **STT** | `faster-whisper` (`1.2.1`) — `base` (~150 MB) or `small` `int8` CPU (~450 MB) | ~200–500 MB (lazy-loaded, auto-unloaded after `120s` idle) | Cloud STT (Whisper API) if Hinglish WER fails threshold |
| **Reasoning** | `mgr_central` via Host Ollama (or hybrid fallback) | Shared Ollama slot | Cloud LLM if enabled |
| **TTS** | **Piper** (`OHF-Voice/piper1-gpl`, `rhasspy/piper-voices` `hi_IN-rohan-medium` / `en_US`) | ~80–150 MB | Cloud TTS fallback for mixed Hinglish prosody |

### Hinglish Handling Strategy
- Pass `initial_prompt="Hinglish conversation with Hindi and English tech terms: Research, SEO, Gmail, WhatsApp, n8n, Ollama, Huddle"` to `faster-whisper` to sharply reduce code-switching transcription errors without loading a larger `medium`/`large` model.
- Split Manager output on sentence boundaries (`.`, `।`, `?`, `!`) so Piper starts streaming the first sentence in `< 600ms` while Ollama generates the rest.

## 3. Session, Context, Barge-In & Privacy Controls
- **Voice Session (`voice_sessions` table):** Links `session_id` → `conversation_id` so multi-turn follow-ups (e.g., *"Usme se urgent kaunsa hai?"*) resolve directly against prior Manager turns in PostgreSQL.
- **Barge-In / Interruption:** Sending `barge_in.cancel` over WebSocket immediately stops browser `AudioContext` playback, sets the `asyncio.Event` abort flag on the TTS generator, and optionally sets `cancel:{task_id}` in Redis if a task was mid-flight.
- **Error Recovery:** If `faster-whisper` returns empty/low-confidence audio (`avg_logprob < -1.2`), WS emits `voice.retry` asking *"Samajh nahi aaya, dobara boliye"* rather than dispatching a hallucinated task.
- **Strict No-Retention Default:** Audio frames stay strictly in RAM byte buffers and are zeroed/discarded right after transcription; only the text transcript (and `voice_sessions` metadata: duration, language, latency) is stored.
