"""Slack and Discord notifications through incoming webhooks.

Messages are written to the `notifications` table first (an outbox) inside the same transaction as the
alert change, and delivered after the commit. A slow webhook therefore never holds a database lock,
and a crash between "alert fired" and "message sent" cannot lose the message.
Without a webhook URL the message is still built and stored, with status "dry_run".
"""

import logging
from datetime import datetime
from typing import Any

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import utcnow
from app.models import Notification

log = logging.getLogger(__name__)

COLORS = {"critical": 0xDC2626, "warning": 0xD97706, "ok": 0x16A34A, "info": 0x2563EB}
EMOJI = {
    "critical": ":red_circle:",
    "warning": ":large_orange_circle:",
    "ok": ":large_green_circle:",
    "info": ":information_source:",
}


def slack_payload(title: str, text: str, severity: str) -> dict[str, Any]:
    return {
        "text": f"{EMOJI.get(severity, '')} {title}",  # fallback for notifications on phones
        "blocks": [
            {"type": "header", "text": {"type": "plain_text", "text": title[:150]}},
            {"type": "section", "text": {"type": "mrkdwn", "text": text}},
            {
                "type": "context",
                "elements": [{"type": "mrkdwn", "text": f"QC Fleet Ops · <{settings.dashboard_url}|open dashboard>"}],
            },
        ],
    }


def discord_payload(title: str, text: str, severity: str) -> dict[str, Any]:
    return {
        "username": "QC Fleet Ops",
        "embeds": [
            {
                "title": title[:256],
                "description": text,
                "color": COLORS.get(severity, COLORS["info"]),
                "url": settings.dashboard_url,
                "timestamp": utcnow().isoformat(),
            }
        ],
    }


def queue(
    db: AsyncSession,
    *,
    event: str,
    severity: str,
    title: str,
    text: str,
    at: datetime | None = None,
    status: str = "queued",
) -> None:
    """Add one outbox row per channel. Delivered by `deliver_queued` after the transaction commits."""
    for channel, build in (("slack", slack_payload), ("discord", discord_payload)):
        db.add(
            Notification(
                channel=channel,
                event=event,
                severity=severity,
                title=title,
                payload=build(title, text, severity),
                status=status,
                created_at=at or utcnow(),
            )
        )


def webhook_url(channel: str) -> str:
    return settings.slack_webhook_url if channel == "slack" else settings.discord_webhook_url


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=5.0)


async def deliver_queued(db: AsyncSession) -> int:
    """Send every queued message. Returns how many were processed.

    Messages are claimed with one conditional UPDATE first, so two parallel requests never send the same one.
    """
    claimed = list(
        await db.scalars(
            update(Notification)
            .where(Notification.status == "queued")
            .values(status="sending")
            .returning(Notification.id)
        )
    )
    await db.commit()
    if not claimed:
        return 0
    pending = list(await db.scalars(select(Notification).where(Notification.id.in_(claimed))))
    async with make_client() as client:
        for message in pending:
            url = webhook_url(message.channel)
            if not url:
                message.status = "dry_run"
                continue
            try:
                response = await client.post(url, json=message.payload)
                response.raise_for_status()
                message.status = "sent"
            except httpx.HTTPError as exc:
                log.warning("%s webhook failed: %s", message.channel, exc)
                message.status, message.error = "failed", str(exc)[:300]
    await db.commit()
    return len(pending)
