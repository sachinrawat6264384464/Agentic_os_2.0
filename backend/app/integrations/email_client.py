"""Gmail / IMAP inbox sync and approval-gated SMTP email dispatcher."""

import email
from datetime import UTC, datetime
from email.header import decode_header
from email.message import EmailMessage, Message
from email.utils import parsedate_to_datetime
import imaplib
import smtplib
from typing import Any

from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import EmailRecord


def is_email_configured(settings: Settings) -> bool:
    """Return True when real email address and app password are present."""
    return bool(settings.email_address.strip() and settings.email_app_password.strip())


def _decode_header_text(raw_val: str | None) -> str:
    if not raw_val:
        return ""
    parts: list[str] = []
    for chunk, charset in decode_header(raw_val):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def _extract_snippet(msg: Message, max_len: int = 320) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(part.get("Content-Disposition", "")):
                payload = part.get_payload(decode=True)
                if isinstance(payload, bytes):
                    text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
                    return " ".join(text.split())[:max_len]
        return ""
    payload = msg.get_payload(decode=True)
    if isinstance(payload, bytes):
        text = payload.decode(msg.get_content_charset() or "utf-8", errors="replace")
        return " ".join(text.split())[:max_len]
    return ""


def _parse_received_at(raw_date: str | None) -> datetime:
    if not raw_date:
        return datetime.now(UTC)
    try:
        dt = parsedate_to_datetime(raw_date)
        return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:
        return datetime.now(UTC)


def sync_imap_inbox(db: Session, settings: Settings, limit: int = 15) -> dict[str, Any]:
    """Fetch unread count and latest inbox emails over IMAP SSL into EmailRecord."""
    if not is_email_configured(settings):
        return {"configured": False, "unread_count": 0, "synced_new": 0, "emails": []}

    account = settings.email_address.strip()
    password = settings.email_app_password.strip().replace(" ", "")
    synced_new = 0
    fetched_items: list[dict[str, Any]] = []

    with imaplib.IMAP4_SSL(settings.email_imap_host, settings.email_imap_port, timeout=15) as client:
        client.login(account, password)
        client.select("INBOX", readonly=True)

        _, unseen_data = client.search(None, "UNSEEN")
        unseen_ids = set(unseen_data[0].split()) if unseen_data and unseen_data[0] else set()

        _, all_data = client.search(None, "ALL")
        all_ids = all_data[0].split() if all_data and all_data[0] else []
        recent_ids = list(reversed(all_ids[-limit:]))

        for seq_id in recent_ids:
            _, msg_data = client.fetch(seq_id, "(RFC822)")
            raw_bytes = next((part[1] for part in msg_data if isinstance(part, tuple) and len(part) > 1), b"")
            if not raw_bytes:
                continue
            parsed = email.message_from_bytes(raw_bytes)
            msg_id = (_decode_header_text(parsed.get("Message-ID")) or f"imap-{seq_id.decode()}").strip()[:255]
            sender = (_decode_header_text(parsed.get("From")) or "unknown")[:255]
            subject = (_decode_header_text(parsed.get("Subject")) or "(no subject)")[:500]
            snippet = _extract_snippet(parsed)
            thread_id = (_decode_header_text(parsed.get("In-Reply-To")) or msg_id)[:255]
            received_at = _parse_received_at(parsed.get("Date"))
            is_unread = seq_id in unseen_ids
            classification = "unread_inbox" if is_unread else "inbox"
            priority = "high" if is_unread else "normal"

            existing = db.query(EmailRecord).filter_by(gmail_message_id=msg_id).first()
            if existing is None:
                db.add(
                    EmailRecord(
                        gmail_message_id=msg_id,
                        thread_id=thread_id,
                        sender=sender,
                        subject_summary=subject,
                        classification=classification,
                        priority=priority,
                        received_at=received_at,
                    )
                )
                synced_new += 1
            else:
                existing.classification = classification
                existing.priority = priority

            fetched_items.append(
                {
                    "gmail_message_id": msg_id,
                    "sender": sender,
                    "subject": subject,
                    "snippet": snippet,
                    "is_unread": is_unread,
                    "received_at": received_at.isoformat(),
                }
            )
        db.commit()

    return {
        "configured": True,
        "account": account,
        "unread_count": len(unseen_ids),
        "synced_new": synced_new,
        "emails": fetched_items,
    }


def send_smtp_email(
    settings: Settings,
    to_email: str,
    subject: str,
    body: str,
    in_reply_to: str = "",
) -> dict[str, Any]:
    """Send an approved email reply via SMTP SSL or STARTTLS."""
    if not is_email_configured(settings):
        raise ValueError("email_credentials_not_configured")

    sender = settings.email_address.strip()
    password = settings.email_app_password.strip().replace(" ", "")

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to_email
    msg["Subject"] = subject
    if in_reply_to.startswith("<") and in_reply_to.endswith(">"):
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(body)

    if settings.email_smtp_port == 465:
        with smtplib.SMTP_SSL(settings.email_smtp_host, settings.email_smtp_port, timeout=15) as smtp:
            smtp.login(sender, password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(settings.email_smtp_host, settings.email_smtp_port, timeout=15) as smtp:
            smtp.starttls()
            smtp.login(sender, password)
            smtp.send_message(msg)

    return {"sent": True, "from": sender, "to": to_email, "subject": subject}
