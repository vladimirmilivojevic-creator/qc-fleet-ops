"""Inventory, live state, metrics, activity log and the simulation controls."""

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app import clock, notify, reports, seed
from app.config import settings
from app.deps import DB, Admin, CurrentUser, Operator, advance_clock
from app.models import Alert, Event, Fault, Incident, MetricSample, Node, QcSystem
from app.schemas import EventOut, FleetOut, MetricSampleOut, SystemDetailOut, SystemOut

router = APIRouter(prefix="/api", tags=["fleet"], dependencies=[Depends(advance_clock)])


@router.get("/fleet")
async def fleet(db: DB, user: CurrentUser) -> FleetOut:
    """Every system with its nodes, current status and latest readings."""
    state = await clock.get_state(db)
    systems = await db.scalars(select(QcSystem).options(selectinload(QcSystem.nodes)).order_by(QcSystem.code))
    statuses = await reports.system_statuses(db)
    out = []
    for system in systems:
        system_status, active = statuses[system.id]
        out.append(
            SystemOut(
                id=system.id,
                code=system.code,
                name=system.name,
                model=system.model,
                location=system.location,
                role=system.role,
                status=system_status,
                active_alerts=active,
                nodes=[reports.node_out(n) for n in system.nodes],
            )
        )
    return FleetOut(
        clock=state.clock,
        tick=state.tick,
        tick_seconds=settings.sim_tick_seconds,
        outage_running=bool(await db.scalar(select(Fault.id).where(Fault.end_tick > state.tick).limit(1))),
        firing_alerts=await db.scalar(select(func.count()).select_from(Alert).where(Alert.state == "firing")),
        open_incidents=await db.scalar(
            select(func.count()).select_from(Incident).where(Incident.resolved_at.is_(None))
        ),
        systems=out,
    )


@router.get("/systems/{code}")
async def system_detail(code: str, db: DB, user: CurrentUser) -> SystemDetailOut:
    system = await db.scalar(select(QcSystem).where(QcSystem.code == code).options(selectinload(QcSystem.nodes)))
    if system is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "System not found")
    now = (await clock.get_state(db)).clock
    incidents = [i for i in await reports.incidents_since(db, now - timedelta(days=30)) if i.system_id == system.id]
    system_status, active = (await reports.system_statuses(db))[system.id]
    return SystemDetailOut(
        id=system.id,
        code=system.code,
        name=system.name,
        model=system.model,
        location=system.location,
        role=system.role,
        status=system_status,
        active_alerts=active,
        nodes=[reports.node_out(n) for n in system.nodes],
        incidents=[reports.incident_out(i) for i in incidents[:10]],
        **reports.availability(incidents, now),
    )


@router.get("/nodes/{node_id}/metrics")
async def node_metrics(
    node_id: int, db: DB, user: CurrentUser, minutes: int = Query(15, ge=1, le=120)
) -> list[MetricSampleOut]:
    now = (await clock.get_state(db)).clock
    samples = await db.scalars(
        select(MetricSample)
        .where(MetricSample.node_id == node_id, MetricSample.ts >= now - timedelta(minutes=minutes))
        .order_by(MetricSample.ts)
    )
    return [MetricSampleOut.model_validate(s) for s in samples]


@router.get("/events")
async def events(db: DB, user: CurrentUser, limit: int = Query(40, ge=1, le=200)) -> list[EventOut]:
    rows = await db.scalars(select(Event).order_by(Event.ts.desc(), Event.id.desc()).limit(limit))
    return [EventOut.model_validate(e) for e in rows]


@router.post("/simulation/outage", status_code=status.HTTP_201_CREATED)
async def start_outage(db: DB, user: Operator) -> dict[str, Any]:
    """Inject the scripted outage: FPGA clock loss + rack overheating on qc-inn-02, flapping uplink on qc-inn-03."""
    try:
        faults = await clock.start_outage(db, user.full_name)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return {"faults": [{"node_id": f.node_id, "kind": f.kind, "label": f.label} for f in faults]}


@router.post("/simulation/reset")
async def reset(db: DB, user: Admin) -> dict[str, str]:
    """Delete everything and load the demo data again."""
    await seed.reset_demo(db)
    await notify.deliver_queued(db)
    return {"status": "reset"}


# Ansible group for each node kind
KIND_GROUPS = {"control_pc": "control_pcs", "fpga_controller": "fpga_controllers", "switch": "switches", "pdu": "pdus"}


@router.get("/inventory/ansible")
async def ansible_inventory(db: DB, user: CurrentUser) -> dict[str, Any]:
    """Dynamic inventory in Ansible's JSON format: Fleet Ops is the source of truth for hosts and groups.

    Used by infra/ansible/inventory/fleet_ops.py.
    """
    nodes = await db.scalars(select(Node).options(selectinload(Node.system)).order_by(Node.hostname))
    groups: dict[str, dict[str, list[str]]] = {}
    hostvars = {}
    for node in nodes:
        for group in (KIND_GROUPS[node.kind], node.system.role, node.system.code.replace("-", "_")):
            groups.setdefault(group, {"hosts": []})["hosts"].append(node.hostname)
        hostvars[node.hostname] = {
            "ansible_host": node.ip_address,
            "qc_system": node.system.code,
            "node_kind": node.kind,
            "current_version": node.version,
        }
    return {"_meta": {"hostvars": hostvars}, "all": {"children": sorted(groups)}, **groups}
