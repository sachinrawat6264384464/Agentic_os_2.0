"""Daily AI Huddle Generator (P8): grounded strictly in PostgreSQL operational records."""

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.agents.reporting_agent import compute_grounded_metrics
from app.db.models import HuddleReport


def generate_daily_huddle(db: Session, report_date: date | None = None) -> HuddleReport:
    """Compute real company metrics and upsert today's HuddleReport."""
    target_date = report_date or datetime.now(UTC).date()
    snapshot: dict[str, Any] = compute_grounded_metrics(db, since_hours=24)

    narrative = (
        f"# Daily AI Huddle ({target_date.isoformat()})\n\n"
        f"- **Completed tasks (24h):** {snapshot['tasks_completed']}\n"
        f"- **Pending tasks:** {snapshot['tasks_pending']}\n"
        f"- **Failed tasks (24h):** {snapshot['tasks_failed']}\n"
        f"- **Pending Owner approvals:** {snapshot['pending_approvals']}\n"
        f"- **Important emails:** {snapshot['important_emails']}\n"
        f"- **Important WhatsApp messages:** {snapshot['important_whatsapp']}\n"
        f"- **Research reports:** {snapshot['research_reports']}\n"
        f"- **Keyword opportunities:** {snapshot['keyword_opportunities']}\n"
    )

    existing = db.query(HuddleReport).filter_by(report_date=target_date).first()
    if existing is not None:
        existing.snapshot_json = snapshot
        existing.narrative_markdown = narrative
        db.commit()
        return existing

    report = HuddleReport(
        report_date=target_date,
        snapshot_json=snapshot,
        narrative_markdown=narrative,
        generated_by="dept_reporting",
    )
    db.add(report)
    db.commit()
    return report
