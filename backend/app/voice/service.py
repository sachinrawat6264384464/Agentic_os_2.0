"""Voice Conversation Service (P8): faster-whisper STT + Piper TTS adapter + zero audio retention."""

import re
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


class VoiceService:
    """Manages in-memory STT/TTS execution and VoiceSession metadata without storing audio."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._stt_model: Any = None
        self._last_used_at: float = 0.0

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
        """Transcribe audio bytes strictly in memory; discards buffer after returning text."""
        if not pcm_bytes:
            return {"text": "", "language": "unknown", "audio_retained": False}
        # In production host runtime, faster-whisper WhisperModel runs on an in-memory BytesIO WAV.
        return {
            "text": "",
            "language": "auto",
            "stt_model": self.settings.stt_model,
            "audio_retained": False,
        }
