"""Central Notification Service (P9): deduplication, multi-channel routing, read/unread state."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.security import canonical_payload_hash
from app.db.models import Notification, NotificationDelivery


def create_notification(
    db: Session,
    notif_type: str,
    title: str,
    body: str,
    priority: str = "normal",
    user_id: UUID | None = None,
    dedupe_scope: str = "",
    cooldown_minutes: int = 60,
    channels: list[str] | None = None,
    meta: dict[str, Any] | None = None,
) -> tuple[Notification, bool]:
    """Create or deduplicate a notification within the cooldown window. Returns (row, was_deduped)."""
    dedupe_key = canonical_payload_hash(
        {"type": notif_type, "scope": dedupe_scope or title}
    )[:64]
    cutoff = datetime.now(UTC) - timedelta(minutes=cooldown_minutes)
    existing = (
        db.query(Notification)
        .filter(Notification.dedupe_key == dedupe_key, Notification.created_at >= cutoff)
        .first()
    )
    if existing is not None:
        existing.occurrence_count += 1
        db.commit()
        return existing, True

    row = Notification(
        user_id=user_id,
        notif_type=notif_type,
        priority=priority,
        title=title[:250],
        body=body,
        dedupe_key=dedupe_key,
        occurrence_count=1,
        status="unread",
        meta=meta or {},
    )
    db.add(row)
    db.flush()

    for ch in channels or ["in_app"]:
        db.add(
            NotificationDelivery(
                notification_id=row.id,
                channel=ch,
                status="sent" if ch == "in_app" else "pending",
                attempt_count=1 if ch == "in_app" else 0,
                delivered_at=datetime.now(UTC) if ch == "in_app" else None,
            )
        )
    db.commit()
    return row, False


def mark_notification_read(db: Session, notification_id: UUID) -> Notification | None:
    row = db.get(Notification, notification_id)
    if row is None:
        return None
    row.status = "read"
    row.read_at = datetime.now(UTC)
    db.commit()
    return row
