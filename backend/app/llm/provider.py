"""LLM & Embedding Provider Layer (Ollama local-first with semaphore cap + optional fallback)."""

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

import httpx
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import LlmUsage


@dataclass
class LlmResponse:
    content: str
    model: str
    provider: str
    tokens_in: int = 0
    tokens_out: int = 0
    duration_ms: int = 0
    cost_usd: float = 0.0


class LlmClientProtocol(Protocol):
    """Protocol implemented by live Ollama client and test fakes."""

    async def chat(
        self,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> LlmResponse: ...

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class OllamaLlmClient:
    """Host Ollama /api/chat & /api/embed client with concurrency serialization for 8 GB RAM."""

    _semaphores: dict[int, asyncio.Semaphore] = {}

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _get_semaphore(self) -> asyncio.Semaphore:
        cap = max(1, self.settings.max_concurrent_local_llm_calls)
        if cap not in self._semaphores:
            self._semaphores[cap] = asyncio.Semaphore(cap)
        return self._semaphores[cap]

    async def chat(
        self,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> LlmResponse:
        """Send chat completion to local Ollama /api/chat under concurrency cap."""
        payload: dict[str, Any] = {
            "model": self.settings.ollama_chat_model,
            "messages": messages,
            "stream": False,
            "keep_alive": self.settings.ollama_keep_alive,
            "options": {"temperature": temperature, "num_predict": 320},
        }
        if json_schema is not None:
            payload["format"] = json_schema

        t0 = time.monotonic()
        async with self._get_semaphore():
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(
                    f"{self.settings.ollama_base_url.rstrip('/')}/api/chat",
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()

        duration_ms = int((time.monotonic() - t0) * 1000)
        return LlmResponse(
            content=data.get("message", {}).get("content", ""),
            model=data.get("model", self.settings.ollama_chat_model),
            provider="ollama",
            tokens_in=int(data.get("prompt_eval_count", 0)),
            tokens_out=int(data.get("eval_count", 0)),
            duration_ms=duration_ms,
            cost_usd=0.0,
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings via Ollama /api/embed."""
        payload = {
            "model": self.settings.ollama_embed_model,
            "input": texts,
            "keep_alive": self.settings.ollama_keep_alive,
        }
        async with self._get_semaphore():
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(
                    f"{self.settings.ollama_base_url.rstrip('/')}/api/embed",
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
        return list(data.get("embeddings", []))


def record_llm_usage(
    db: Session,
    agent_id: str,
    response: LlmResponse,
    task_id: UUID | None = None,
) -> LlmUsage:
    """Persist LLM token & cost telemetry in PostgreSQL."""
    row = LlmUsage(
        task_id=task_id,
        agent_id=agent_id,
        provider=response.provider,
        model=response.model,
        tokens_in=response.tokens_in,
        tokens_out=response.tokens_out,
        cost_usd=response.cost_usd,
        duration_ms=response.duration_ms,
    )
    db.add(row)
    db.flush()
    return row


def safe_parse_json(raw: str) -> dict[str, Any]:
    """Parse JSON from model output defensively."""
    stripped = raw.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        stripped = "\n".join(line for line in lines if not line.startswith("```")).strip()
    parsed = json.loads(stripped)
    if isinstance(parsed, dict):
        return parsed
    return {"data": parsed}
