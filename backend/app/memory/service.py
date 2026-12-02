"""Memory layers, text chunking, Qdrant vector storage, and deletion endpoints (P7)."""

from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import MemoryRecord
from app.llm.provider import LlmClientProtocol, OllamaLlmClient


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 80) -> list[str]:
    """Split text into overlapping word-boundary chunks for local embeddings."""
    words = text.split()
    if not words:
        return []
    chunks: list[str] = []
    step = max(1, chunk_size - overlap)
    for start in range(0, len(words), step):
        part = " ".join(words[start : start + chunk_size])
        if part:
            chunks.append(part)
        if start + chunk_size >= len(words):
            break
    return chunks


class MemoryService:
    """Coordinates PostgreSQL memory_records with Qdrant collections."""

    COLLECTIONS = ("knowledge", "research", "memory_episodic", "skills_index")

    def __init__(
        self,
        llm: LlmClientProtocol | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.llm = llm or OllamaLlmClient(self.settings)

    async def store_memory(
        self,
        db: Session,
        collection: str,
        content: str,
        department_key: str = "general",
        source_type: str = "note",
        trust_level: str = "untrusted",
        sync_qdrant: bool = True,
    ) -> MemoryRecord:
        point_id = str(uuid4())
        record = MemoryRecord(
            collection=collection,
            department_key=department_key,
            source_type=source_type,
            trust_level=trust_level,
            content_summary=content[:1000],
            qdrant_point_id=point_id,
        )
        db.add(record)
        db.commit()

        if sync_qdrant:
            try:
                vectors = await self.llm.embed([content[:2000]])
                if vectors:
                    async with httpx.AsyncClient(timeout=10.0) as client:
                        await client.put(
                            f"{self.settings.qdrant_url.rstrip('/')}/collections/{collection}/points",
                            json={
                                "points": [
                                    {
                                        "id": point_id,
                                        "vector": vectors[0],
                                        "payload": {
                                            "department": department_key,
                                            "source_type": source_type,
                                            "trust_level": trust_level,
                                            "summary": content[:1000],
                                        },
                                    }
                                ]
                            },
                        )
            except Exception:
                # Keep relational record durable even if Qdrant is offline in dev
                pass
        return record

    async def delete_memory(
        self,
        db: Session,
        memory_id: UUID,
        sync_qdrant: bool = True,
    ) -> bool:
        record = db.get(MemoryRecord, memory_id)
        if record is None:
            return False
        collection = record.collection
        point_id = record.qdrant_point_id
        db.delete(record)
        db.commit()
        if sync_qdrant:
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    await client.post(
                        f"{self.settings.qdrant_url.rstrip('/')}/collections/{collection}/points/delete",
                        json={"points": [point_id]},
                    )
            except Exception:
                pass
        return True

    def search_relational_fallback(
        self,
        db: Session,
        query: str,
        department_key: str | None = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        q = db.query(MemoryRecord)
        if department_key:
            q = q.filter(MemoryRecord.department_key == department_key)
        rows = q.order_by(MemoryRecord.created_at.desc()).limit(50).all()
        terms = [t.lower() for t in query.split() if len(t) > 2]
        matched = [
            {
                "id": str(r.id),
                "collection": r.collection,
                "department": r.department_key,
                "trust_level": r.trust_level,
                "summary": r.content_summary,
            }
            for r in rows
            if not terms or any(t in r.content_summary.lower() for t in terms)
        ]
        return matched[:limit]
