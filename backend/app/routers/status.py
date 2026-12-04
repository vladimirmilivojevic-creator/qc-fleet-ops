"""Public endpoints (no login): the status page and a Prometheus scrape endpoint."""

from datetime import timedelta

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import clock, domain, reports
from app.deps import DB, advance_clock
from app.models import Node, QcSystem
from app.schemas import StatusDay, StatusOut, StatusSystem

router = APIRouter(tags=["public"], dependencies=[Depends(advance_clock)])

OVERALL = {
    "outage": "Partial outage",
    "degraded": "Degraded performance",
    "maintenance": "Maintenance in progress",
    "operational": "All systems operational",
}


@router.get("/api/status")
async def status_page(db: DB) -> StatusOut:
    """Per system: current status, uptime over 24 h / 7 d / 30 d, MTTR and downtime per day."""
    now = (await clock.get_state(db)).clock
    incidents = await reports.incidents_since(db, now - timedelta(days=30))
    statuses = await reports.system_statuses(db)
    systems = []
    for system in await db.scalars(select(QcSystem).order_by(QcSystem.code)):
        own = [i for i in incidents if i.system_id == system.id]
        intervals = [(i.started_at, i.resolved_at) for i in own]
        systems.append(
            StatusSystem(
                code=system.code,
                name=system.name,
                model=system.model,
                status=statuses[system.id][0],
                incidents_30d=len(own),
                days=[StatusDay(date=d, down_minutes=m) for d, m in domain.daily_downtime(intervals, 30, now)],
                **reports.availability(own, now),
            )
        )
    worst = min((s.status for s in systems), key=list(OVERALL).index, default="operational")
    return StatusOut(
        overall=OVERALL[worst],
        generated_at=now,
        systems=systems,
        incidents=[reports.incident_out(i) for i in incidents[:10]],
    )


@router.get("/metrics", response_class=PlainTextResponse)
async def prometheus_metrics(db: DB) -> str:
    """Latest reading of every node in Prometheus text format, so Prometheus/Grafana can scrape the fleet."""
    nodes = await db.scalars(select(Node).options(selectinload(Node.system)).order_by(Node.hostname))
    series: dict[str, list[str]] = {}
    for node in nodes:
        labels = f'system="{node.system.code}",node="{node.hostname}",kind="{node.kind}"'
        for metric, value in (node.last_values or {}).items():
            series.setdefault(metric, []).append(f"qc_node_{metric}{{{labels}}} {value}")
    lines = []
    for metric, samples in series.items():
        lines += [f"# TYPE qc_node_{metric} gauge", *samples]
    return "\n".join(lines) + "\n"
