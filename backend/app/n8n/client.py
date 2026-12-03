"""n8n HMAC webhook client, inbound event deduplication, and approval execution gate."""

import json
import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.security import canonical_payload_hash, sign_hmac, verify_hmac
from app.db.models import Approval, WorkflowExecution


class N8nClient:
    """Outbound HMAC-signed webhook caller for n8n workflows."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def trigger_workflow(
        self,
        webhook_path: str,
        idempotency_key: str,
        task_id: UUID | None,
        payload: dict[str, Any],
        timeout_s: float = 120.0,
    ) -> dict[str, Any]:
        """POST signed JSON payload to n8n /webhook/<path>."""
        body = {
            "idempotency_key": idempotency_key,
            "task_id": str(task_id) if task_id else None,
            "callback_url": f"http://host.docker.internal:{self.settings.backend_port}/api/v1/events/workflow-result",
            "payload": payload,
        }
        raw = json.dumps(body, separators=(",", ":")).encode("utf-8")
        ts = int(time.time())
        sig = sign_hmac(self.settings.n8n_webhook_secret, ts, raw)
        url = f"{self.settings.n8n_base_url.rstrip('/')}/webhook/{webhook_path.lstrip('/')}"
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            resp = await client.post(
                url,
                content=raw,
                headers={
                    "Content-Type": "application/json",
                    "X-Timestamp": str(ts),
                    "X-Signature": sig,
                },
            )
            resp.raise_for_status()
            return dict(resp.json())


def process_inbound_n8n_event(
    db: Session,
    raw_body: bytes,
    timestamp_str: str | None,
    signature: str | None,
    event_data: dict[str, Any],
    settings: Settings | None = None,
) -> tuple[bool, str, WorkflowExecution | None]:
    """Verify HMAC signature + replay window and deduplicate via idempotency_key."""
    cfg = settings or get_settings()
    if not verify_hmac(cfg.n8n_webhook_secret, timestamp_str, signature, raw_body):
        return False, "invalid_hmac_or_timestamp", None

    idem_key = str(event_data.get("idempotency_key", "")).strip()
    if not idem_key:
        return False, "missing_idempotency_key", None

    existing = db.query(WorkflowExecution).filter_by(idempotency_key=idem_key).first()
    if existing is not None:
        return True, "duplicate_ignored", existing

    task_id_raw = event_data.get("task_id")
    row = WorkflowExecution(
        workflow_id=str(event_data.get("workflow_id", "unknown")),
        execution_id=str(event_data.get("execution_id", "unknown")),
        idempotency_key=idem_key,
        task_id=UUID(str(task_id_raw)) if task_id_raw else None,
        status=str(event_data.get("status", "completed")),
        payload=dict(event_data.get("payload", {})),
    )
    db.add(row)
    db.commit()
    return True, "accepted", row


def verify_approval_for_execution(
    db: Session,
    approval_id: UUID,
    action_type: str,
    payload: dict[str, Any],
) -> tuple[bool, str]:
    """Enforce approval status, expiry, and exact payload_hash match (WF-SUB-09)."""
    appr = db.get(Approval, approval_id)
    if appr is None:
        return False, "approval_not_found"
    if appr.status != "approved":
        return False, f"approval_status_{appr.status}"
    expires = appr.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if datetime.now(UTC) > expires:
        appr.status = "expired"
        db.commit()
        return False, "approval_expired"
    expected_hash = canonical_payload_hash({"action_type": action_type, "payload": payload})
    if expected_hash != appr.payload_hash:
        return False, "payload_hash_mismatch"
    return True, "permitted"
