"""Read-side helpers shared by the dashboard and the public status page: system status, uptime, MTTR."""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import domain, simulator
from app.models import Alert, Incident, Node, QcSystem
from app.schemas import IncidentOut, NodeOut


async def system_statuses(db: AsyncSession) -> dict[int, tuple[str, int]]:
    """system_id -> (status, number of active alerts)."""
    alerts = await db.scalars(
        select(Alert)
        .where((Alert.state != "ok") | Alert.flapping)
        .options(selectinload(Alert.rule), selectinload(Alert.node))
    )
    firing: dict[int, list[str]] = {}
    active: dict[int, int] = {}
    for alert in alerts:
        system_id = alert.node.system_id
        active[system_id] = active.get(system_id, 0) + 1
        if alert.state == "firing":
            firing.setdefault(system_id, []).append(alert.rule.severity)

    in_maintenance = set(await db.scalars(select(Node.system_id).where(Node.status == "maintenance")))
    system_ids = await db.scalars(select(QcSystem.id))
    return {
        sid: (domain.system_status(firing.get(sid, []), sid in in_maintenance), active.get(sid, 0))
        for sid in system_ids
    }


async def incidents_since(db: AsyncSession, since: datetime) -> list[Incident]:
    """Incidents that overlap the period from `since` until now, newest first."""
    return list(
        await db.scalars(
            select(Incident)
            .where((Incident.resolved_at.is_(None)) | (Incident.resolved_at >= since))
            .options(selectinload(Incident.system))
            .order_by(Incident.started_at.desc())
        )
    )


def incident_out(incident: Incident) -> IncidentOut:
    duration = None
    if incident.resolved_at:
        duration = round((incident.resolved_at - incident.started_at).total_seconds() / 60, 1)
    return IncidentOut(
        id=incident.id,
        system_code=incident.system.code,
        title=incident.title,
        started_at=incident.started_at,
        resolved_at=incident.resolved_at,
        duration_minutes=duration,
    )


def availability(incidents: list[Incident], now: datetime) -> dict[str, float | None]:
    """Uptime for 24 h / 7 d / 30 d and MTTR over 30 days for one system."""
    intervals = [(i.started_at, i.resolved_at) for i in incidents]
    month = [(s, r) for s, r in intervals if (r or now) >= now - timedelta(days=30)]
    return {
        "uptime_24h": domain.uptime_pct(intervals, now - timedelta(hours=24), now),
        "uptime_7d": domain.uptime_pct(intervals, now - timedelta(days=7), now),
        "uptime_30d": domain.uptime_pct(intervals, now - timedelta(days=30), now),
        "mttr_minutes_30d": domain.mttr_minutes(month),
    }


def node_out(node: Node) -> NodeOut:
    out = NodeOut.model_validate(node)
    out.health_check = simulator.HEALTH_CHECKS[node.kind]
    return out
