"""Memory layers, text chunking, live Qdrant vector sync/search, and deletion endpoints (P7)."""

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
    """Coordinates PostgreSQL memory_records with live Qdrant collections."""

    COLLECTIONS = ("knowledge", "research", "memory_episodic", "skills_index")

    def __init__(
        self,
        llm: LlmClientProtocol | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.llm = llm or OllamaLlmClient(self.settings)

    async def _ensure_qdrant_collection(self, client: httpx.AsyncClient, collection: str, vector_size: int) -> None:
        base = self.settings.qdrant_url.rstrip("/")
        chk = await client.get(f"{base}/collections/{collection}")
        if chk.status_code == 404:
            await client.put(
                f"{base}/collections/{collection}",
                json={"vectors": {"size": vector_size, "distance": "Cosine"}},
            )

    async def store_memory(
        self,
        db: Session,
        collection: str,
        content: str,
        department_key: str = "general",
        source_type: str = "note",
        trust_level: str = "owner_verified",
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
                if vectors and vectors[0]:
                    async with httpx.AsyncClient(timeout=10.0) as client:
                        await self._ensure_qdrant_collection(client, collection, len(vectors[0]))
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
                # Keep relational PostgreSQL record durable even if embed model isn't pulled yet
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

    async def search_semantic(
        self,
        db: Session,
        query: str,
        collection: str = "knowledge",
        department_key: str | None = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """Search Qdrant semantically via Ollama embeddings; falls back to PostgreSQL text match."""
        if query.strip():
            try:
                vectors = await self.llm.embed([query])
                if vectors and vectors[0]:
                    body: dict[str, Any] = {"vector": vectors[0], "limit": limit, "with_payload": True}
                    if department_key:
                        body["filter"] = {"must": [{"key": "department", "match": {"value": department_key}}]}
                    async with httpx.AsyncClient(timeout=5.0) as client:
                        resp = await client.post(
                            f"{self.settings.qdrant_url.rstrip('/')}/collections/{collection}/points/search",
                            json=body,
                        )
                        if resp.status_code == 200:
                            hits = resp.json().get("result", [])
                            if hits:
                                return [
                                    {
                                        "id": str(h.get("id")),
                                        "score": h.get("score"),
                                        "collection": collection,
                                        **(h.get("payload") or {}),
                                    }
                                    for h in hits
                                ]
            except Exception:
                pass
        return self.search_relational_fallback(db, query, department_key=department_key, limit=limit)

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
