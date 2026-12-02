"""Voice Conversation Service (P8): real faster-whisper STT + sentence chunker + zero audio retention."""

import io
import re
import time
import wave
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import VoiceSession

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?।])\s+")


def split_tts_sentences(text: str) -> list[str]:
    """Split Manager response into low-latency sentence chunks for streaming TTS."""
    cleaned = text.strip()
    if not cleaned:
        return []
    return [part.strip() for part in _SENTENCE_SPLIT.split(cleaned) if part.strip()]


def pcm16_to_wav_buffer(pcm_bytes: bytes, sample_rate: int = 16000) -> io.BytesIO:
    """Wrap raw PCM16 mono bytes into an in-memory WAV stream without touching disk."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    buf.seek(0)
    return buf


class VoiceService:
    """Manages real faster-whisper in-memory STT and VoiceSession metadata without storing audio."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._stt_model: Any = None
        self._last_used_at: float = 0.0

    def _get_stt_model(self) -> Any:
        if self._stt_model is None:
            from faster_whisper import WhisperModel

            self._stt_model = WhisperModel(
                self.settings.stt_model,
                device="cpu",
                compute_type=self.settings.stt_compute_type,
            )
        self._last_used_at = time.monotonic()
        return self._stt_model

    def start_session(self, db: Session, conversation_id: UUID) -> VoiceSession:
        session = VoiceSession(
            conversation_id=conversation_id,
            stt_model=self.settings.stt_model,
            tts_voice=self.settings.tts_voice,
            detected_languages=[],
            turn_count=0,
        )
        db.add(session)
        db.commit()
        return session

    def record_turn(self, db: Session, session_id: UUID, language: str = "hinglish") -> None:
        session = db.get(VoiceSession, session_id)
        if session is None:
            return
        langs = list(session.detected_languages or [])
        if language not in langs:
            langs.append(language)
        session.detected_languages = langs
        session.turn_count += 1
        db.commit()

    def end_session(self, db: Session, session_id: UUID) -> None:
        session = db.get(VoiceSession, session_id)
        if session:
            session.ended_at = datetime.now(UTC)
            db.commit()

    def unload_idle_stt(self) -> bool:
        """Free ~450 MB RAM when STT is idle so Ollama has headroom on 8 GB hosts."""
        if self._stt_model is not None:
            self._stt_model = None
            return True
        return False

    def transcribe_pcm_bytes(self, pcm_bytes: bytes) -> dict[str, Any]:
        """Transcribe PCM16 16kHz bytes strictly in memory with faster-whisper; zero disk retention."""
        if not pcm_bytes:
            return {"text": "", "language": "unknown", "audio_retained": False}
        model = self._get_stt_model()
        wav_buf = pcm16_to_wav_buffer(pcm_bytes)
        segments, info = model.transcribe(
            wav_buf,
            initial_prompt="Hinglish conversation with Hindi and English tech terms: Research, SEO, Gmail, WhatsApp, n8n, Ollama, Huddle",
        )
        text = " ".join(seg.text.strip() for seg in segments).strip()
        return {
            "text": text,
            "language": getattr(info, "language", "auto"),
            "stt_model": self.settings.stt_model,
            "audio_retained": False,
        }
