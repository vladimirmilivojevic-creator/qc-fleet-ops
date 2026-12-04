"""Activity log (the feed on the dashboard), optionally with a Slack/Discord message."""

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app import notify
from app.models import Event


def record(
    db: AsyncSession,
    ts: datetime,
    kind: str,
    message: str,
    *,
    severity: str = "info",
    system_code: str | None = None,
    actor: str | None = None,
    notify_text: str | None = None,
    notify_event: str | None = None,
) -> None:
    """Add an event. With `notify_text`, also queue a Slack and Discord message about it."""
    db.add(Event(ts=ts, kind=kind, severity=severity, message=message, system_code=system_code, actor=actor))
    if notify_text is not None:
        notify.queue(db, event=notify_event or kind, severity=severity, title=message, text=notify_text, at=ts)
