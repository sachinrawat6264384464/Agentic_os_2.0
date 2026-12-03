"""Proactive Intelligence Engine (P9): 2-stage scoring, cooldowns, and action proposals."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.security import canonical_payload_hash
from app.db.models import AuditLog, ProactiveEvent
from app.notifications.service import create_notification

_BASE_EVENT_SCORES: dict[str, int] = {
    "important_client_email": 80,
    "linkedin_engagement_spike": 85,
    "broken_links_spike": 65,
    "tech_trend": 45,
    "github_failing_build": 75,
    "approaching_deadline": 70,
    "missing_report": 75,
    "task_stuck": 65,
    "business_opportunity": 60,
}


def evaluate_proactive_event(
    db: Session,
    event_type: str,
    source: str,
    entity_id: str,
    summary: str,
    metadata: dict[str, Any] | None = None,
    cooldown_minutes: int = 720,
    min_notify_score: int = 50,
) -> dict[str, Any]:
    """Detect -> Score -> Dedupe -> Propose Action -> Notify -> Audit."""
    meta = metadata or {}
    fingerprint = canonical_payload_hash({"event_type": event_type, "entity_id": entity_id})[:64]
    cutoff = datetime.now(UTC) - timedelta(minutes=cooldown_minutes)

    duplicate = (
        db.query(ProactiveEvent)
        .filter(ProactiveEvent.fingerprint == fingerprint, ProactiveEvent.created_at >= cutoff)
        .first()
    )
    if duplicate is not None:
        return {"status": "suppressed_cooldown", "event_id": str(duplicate.id)}

    score = _BASE_EVENT_SCORES.get(event_type, 40) + int(meta.get("score_boost", 0))
    score = max(0, min(100, score))

    requires_approval = event_type in ("important_client_email", "linkedin_engagement_spike", "business_opportunity")
    proposed_action = {
        "suggested_department": meta.get("department", "research"),
        "action": f"Investigate and prepare response for {event_type}",
        "requires_approval_to_send": requires_approval,
    }

    ev = ProactiveEvent(
        event_type=event_type,
        source=source,
        fingerprint=fingerprint,
        raw_summary=summary,
        importance_score=score,
        status="proposed" if score >= min_notify_score else "logged_low_priority",
        proposed_action=proposed_action,
    )
    db.add(ev)
    db.flush()

    notified = False
    if score >= min_notify_score:
        prio = "urgent" if score >= 80 else "high"
        create_notification(
            db,
            notif_type="proactive_recommendation",
            title=f"Proactive Alert: {event_type}",
            body=summary,
            priority=prio,
            dedupe_scope=fingerprint,
            cooldown_minutes=cooldown_minutes,
            channels=["in_app", "browser"] if score >= 80 else ["in_app"],
        )
        notified = True

    db.add(
        AuditLog(
            actor_id="proactive_engine",
            action="proactive.event_evaluated",
            target_type="proactive_event",
            target_id=str(ev.id),
            details={"score": score, "notified": notified},
        )
    )
    db.commit()
    return {
        "status": ev.status,
        "event_id": str(ev.id),
        "score": score,
        "notified": notified,
        "proposed_action": proposed_action,
    }
