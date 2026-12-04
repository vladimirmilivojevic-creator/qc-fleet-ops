"""The simulated clock.

Nothing runs in the background: before answering, the API moves the simulated fleet forward to "now",
one tick (5 s) at a time. This works on serverless hosting, where nothing runs between requests.

Two requests can arrive together. Each one tries to claim the next ticks with a conditional UPDATE
(`... WHERE tick = <the value I read>`); only one can win, the other simply skips. Same result on
PostgreSQL (row lock, then the WHERE is re-checked) and SQLite (database write lock).
"""

from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import activity, backups, monitoring, rollouts, simulator
from app.config import settings
from app.db import utcnow
from app.domain import format_gap
from app.models import (
    Alert,
    AlertRule,
    BackupJob,
    Fault,
    Incident,
    MetricSample,
    Node,
    QcSystem,
    Rollout,
    RolloutStep,
    SimState,
)


def tick_length() -> timedelta:
    return timedelta(seconds=settings.sim_tick_seconds)


async def get_state(db: AsyncSession) -> SimState:
    return await db.scalar(select(SimState))


async def load_fleet(db: AsyncSession, from_tick: int) -> monitoring.Fleet:
    systems = list(await db.scalars(select(QcSystem).order_by(QcSystem.code)))
    nodes = list(await db.scalars(select(Node).options(selectinload(Node.system)).order_by(Node.id)))
    alerts = await db.scalars(select(Alert).options(selectinload(Alert.rule), selectinload(Alert.node)))
    incidents = await db.scalars(select(Incident).where(Incident.resolved_at.is_(None)))
    return monitoring.Fleet(
        systems=systems,
        nodes=nodes,
        rules=list(await db.scalars(select(AlertRule))),
        alerts={(a.rule_id, a.node_id): a for a in alerts},
        open_incidents={i.system_id: i for i in incidents},
        faults=list(await db.scalars(select(Fault).where(Fault.end_tick > from_tick))),
    )


async def active_rollout(db: AsyncSession) -> Rollout | None:
    return await db.scalar(
        select(Rollout)
        .where(Rollout.status.in_(rollouts.ACTIVE))
        .options(
            selectinload(Rollout.release),
            selectinload(Rollout.steps).selectinload(RolloutStep.node).selectinload(Node.system),
        )
    )


async def advance_fleet(db: AsyncSession, now: datetime | None = None) -> int:
    """Simulate every tick between the stored clock and `now`. Returns the number of ticks simulated."""
    now = now or utcnow()
    state = await get_state(db)
    old_tick, old_clock = state.tick, state.clock
    due = int((now - old_clock) / tick_length())
    if due <= 0:
        return 0

    claimed = await db.execute(
        update(SimState)
        .where(SimState.id == state.id, SimState.tick == old_tick)
        .values(tick=old_tick + due, clock=old_clock + due * tick_length()),
        execution_options={"synchronize_session": False},
    )
    if claimed.rowcount != 1:
        await db.rollback()  # another request is simulating these ticks right now
        return 0

    # After a long quiet period (nobody had the demo open) we only simulate the last few minutes.
    skipped = max(0, due - settings.sim_max_catchup_ticks)
    fleet = await load_fleet(db, old_tick)
    rollout = await active_rollout(db)
    jobs = list(await db.scalars(select(BackupJob)))
    if skipped:
        activity.record(
            db,
            old_clock + skipped * tick_length(),
            "simulation",
            f"Simulation resumed: {format_gap(skipped * settings.sim_tick_seconds)} of quiet time skipped",
        )

    for tick in range(old_tick + skipped + 1, old_tick + due + 1):
        ts = old_clock + (tick - old_tick) * tick_length()
        monitoring.run_checks(db, fleet, tick, ts)
        rollouts.advance(db, rollout, fleet.faults, tick, ts)
        await backups.run_due(db, jobs, ts)

    cutoff = old_clock + due * tick_length() - timedelta(minutes=settings.metrics_retention_minutes)
    await db.execute(delete(MetricSample).where(MetricSample.ts < cutoff))
    await db.commit()
    return due - skipped


async def start_outage(db: AsyncSession, actor: str) -> list[Fault]:
    """Inject the scripted outage (see simulator.OUTAGE_SCENARIO) starting at the next tick."""
    state = await get_state(db)
    if await db.scalar(select(Fault.id).where(Fault.end_tick > state.tick)):
        raise ValueError("A simulated outage is already running.")
    nodes = {(n.system.code, n.kind): n for n in await db.scalars(select(Node).options(selectinload(Node.system)))}
    faults = []
    for system_code, kind, fault_kind, offset, duration, label in simulator.OUTAGE_SCENARIO:
        node = nodes[(system_code, kind)]
        start = state.tick + 1 + offset
        faults.append(Fault(node_id=node.id, kind=fault_kind, start_tick=start, end_tick=start + duration, label=label))
    db.add_all(faults)
    activity.record(
        db,
        state.clock,
        "simulation",
        "Simulated outage started: FPGA clock loss and cooling problem on qc-inn-02, flaky uplink on qc-inn-03",
        severity="warning",
        actor=actor,
    )
    await db.commit()
    return faults
