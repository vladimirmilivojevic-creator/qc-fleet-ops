"""Deterministic demo data: four simulated quantum computers, 30 days of history, three demo users.

Run with `python -m app.seed` (it does nothing if the database already has users).
"""

import asyncio
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import activity, backups, notify
from app.config import settings
from app.db import Base, SessionLocal, utcnow
from app.models import (
    AlertRule,
    Backup,
    BackupJob,
    Incident,
    Node,
    Notification,
    QcSystem,
    Release,
    Rollout,
    RolloutStep,
    SimState,
    User,
)
from app.security import hash_password

DEMO_PASSWORD = "demo1234"

USERS = [
    ("admin@fleet.demo", "Lena Huber", "admin"),
    ("operator@fleet.demo", "Markus Steiner", "operator"),
    ("viewer@fleet.demo", "Sophie Wagner", "viewer"),
]

# code, name, model, location, role
SYSTEMS = [
    ("qc-lab-01", "Lab test bench", "PINE SET-UP test bench · canary target", "Innsbruck · R&D lab", "lab"),
    (
        "qc-inn-01",
        "Production system 1",
        "MARMOT-class · 20 qubits · 2× 19-inch racks",
        "Innsbruck DC · row A",
        "production",
    ),
    (
        "qc-inn-02",
        "Production system 2",
        "MARMOT-class · 20 qubits · 2× 19-inch racks",
        "Innsbruck DC · row A",
        "production",
    ),
    ("qc-inn-03", "Cloud queue system", "IBEX-class · 12 qubits · cloud access", "Innsbruck DC · row B", "production"),
]

# hostname suffix, kind, model, rack unit in rack A, last IP octet, current version
NODE_LAYOUT = [
    ("sw", "switch", "48-port 10G top-of-rack switch", 42, 2, "4.2.0"),
    ("cpc", "control_pc", "1U control PC · Linux · ARTIQ master", 38, 10, "2026.11.2"),
    ("fpga", "fpga_controller", "FPGA controller (ARTIQ/Sinara-style core device)", 30, 20, "8.0.4"),
    ("pdu", "pdu", "Metered PDU with temperature and humidity probe", 1, 30, "2.3.1"),
]

# name, node kind (None = all), metric, operator, threshold, severity, for checks, clear checks, description
RULES = [
    ("Node unreachable", None, "up", "<", 1, "critical", 3, 3, "Health check (ping and service check) failed."),
    (
        "FPGA reference clock unlocked",
        "fpga_controller",
        "clock_locked",
        "<",
        1,
        "critical",
        3,
        3,
        "Without the 10 MHz reference the pulse timing is wrong, so the system cannot run jobs.",
    ),
    (
        "FPGA board temperature high",
        "fpga_controller",
        "board_temp_c",
        ">",
        70,
        "warning",
        3,
        3,
        "Hot FPGA boards drift and eventually reset.",
    ),
    (
        "Control PC disk almost full",
        "control_pc",
        "disk_pct",
        ">",
        90,
        "warning",
        3,
        3,
        "Experiment logs and calibration data fill the disk; jobs fail when it is full.",
    ),
    (
        "Control PC CPU saturated",
        "control_pc",
        "cpu_pct",
        ">",
        95,
        "warning",
        6,
        3,
        "The job runner falls behind the queue.",
    ),
    (
        "Switch port errors",
        "switch",
        "port_errors",
        ">",
        50,
        "warning",
        3,
        3,
        "CRC errors per check interval: usually a bad cable or transceiver.",
    ),
    (
        "Rack power above 2 kW budget",
        "pdu",
        "power_w",
        ">",
        2000,
        "warning",
        3,
        3,
        "The system is specified for less than 2 kW from one power plug.",
    ),
    (
        "Rack inlet temperature high",
        "pdu",
        "inlet_temp_c",
        ">",
        23.5,
        "warning",
        3,
        3,
        "Operating range is 22.0 ± 1.5 °C; laser stabilisation drifts outside it.",
    ),
    (
        "Rack inlet temperature low",
        "pdu",
        "inlet_temp_c",
        "<",
        20.5,
        "warning",
        3,
        3,
        "Operating range is 22.0 ± 1.5 °C.",
    ),
    ("Rack humidity high", "pdu", "humidity_pct", ">", 60, "warning", 3, 3, "Keep relative humidity below 60 %."),
]

# component, version, notes, fails health check (demo), days ago
RELEASES = [
    ("control_pc", "2026.11.2", "Monthly OS image: security updates, chrony 4.6.", False, 14),
    ("control_pc", "2026.12.0", "Monthly OS image: kernel security fixes, log rotation for experiment data.", False, 1),
    ("fpga_controller", "8.0.4", "Gateware: current stable release.", False, 40),
    (
        "fpga_controller",
        "8.1.0-rc1",
        "Release candidate with new pulse timing. Demo: this build fails its post-update health check, "
        "so you can watch the automatic rollback.",
        True,
        6,
    ),
    ("fpga_controller", "8.0.5", "Gateware bugfix: watchdog on the reference clock input.", False, 2),
    ("switch", "4.2.0", "Firmware: current stable release.", False, 60),
    ("switch", "4.2.1", "Firmware: fixes an LLDP memory leak.", False, 3),
]

# system, days ago, hour (UTC), duration in minutes, title
INCIDENTS = [
    ("qc-inn-01", 27, 9.5, 18, "Node unreachable on qc-inn-01-cpc (kernel panic)"),
    ("qc-lab-01", 24, 13.3, 55, "Node unreachable on qc-lab-01-cpc (lab power work)"),
    ("qc-inn-02", 21, 3.1, 42, "Node unreachable on qc-inn-02-sw (uplink down)"),
    ("qc-inn-03", 17, 11.0, 25, "Node unreachable on qc-inn-03-cpc"),
    ("qc-inn-01", 11, 14.2, 7, "FPGA reference clock unlocked on qc-inn-01-fpga"),
    ("qc-lab-01", 9, 10.0, 31, "Node unreachable on qc-lab-01-cpc (disk full)"),
    ("qc-inn-02", 6, 16.4, 12, "FPGA reference clock unlocked on qc-inn-02-fpga"),
    ("qc-inn-03", 3, 8.6, 9, "Node unreachable on qc-inn-03-pdu"),
]

# name, kind, description, interval hours, keep daily, keep weekly
BACKUP_JOBS = [
    ("Fleet Ops database", "database", "Inventory, alert rules and releases as a JSON snapshot.", 12, 7, 4),
    (
        "Control PC configs",
        "control_pc_configs",
        "chrony, ARTIQ device_db and the daily calibration file of every control PC.",
        24,
        14,
        8,
    ),
    ("Switch running-configs", "switch_configs", "Running configuration of every top-of-rack switch.", 24, 7, 4),
]


async def seed_demo(db: AsyncSession, now: datetime | None = None) -> bool:
    """Create the demo data. Returns False if the database was not empty."""
    if await db.scalar(select(User.id).limit(1)):
        return False
    now = now or utcnow()

    db.add_all(User(email=e, full_name=n, role=r, password_hash=hash_password(DEMO_PASSWORD)) for e, n, r in USERS)
    systems = add_inventory(db)
    db.add_all(
        AlertRule(
            name=n,
            node_kind=k,
            metric=m,
            operator=o,
            threshold=t,
            severity=s,
            for_checks=f,
            clear_checks=c,
            description=d,
        )
        for n, k, m, o, t, s, f, c, d in RULES
    )
    releases = {
        (c, v): Release(component=c, version=v, notes=n, fails_health_check=f, created_at=now - timedelta(days=d))
        for c, v, n, f, d in RELEASES
    }
    db.add_all(releases.values())
    add_incident_history(db, systems, now)
    await db.flush()
    add_rollout_history(db, systems, releases, now)
    await add_backup_history(db, now)
    # Messages created while building the history are not sent to real Slack/Discord channels later.
    await db.execute(update(Notification).where(Notification.status == "queued").values(status="dry_run"))

    # Start the clock a few minutes back, so the first page view already has a short metrics history.
    db.add(SimState(tick=0, clock=now - settings.sim_max_catchup_ticks * timedelta(seconds=settings.sim_tick_seconds)))
    await db.commit()
    return True


def add_inventory(db: AsyncSession) -> dict[str, QcSystem]:
    systems = {}
    for number, (code, name, model, location, role) in enumerate(SYSTEMS, start=1):
        system = QcSystem(code=code, name=name, model=model, location=location, role=role)
        for suffix, kind, node_model, unit, octet, version in NODE_LAYOUT:
            system.nodes.append(
                Node(
                    hostname=f"{code}-{suffix}",
                    kind=kind,
                    model=node_model,
                    rack="A",
                    rack_unit=unit,
                    ip_address=f"10.20.{number}.{octet}",
                    version=version,
                    status="up",
                    last_values={},
                )
            )
        db.add(system)
        systems[code] = system
    return systems


def add_incident_history(db: AsyncSession, systems: dict[str, QcSystem], now: datetime) -> None:
    for code, days_ago, hour, minutes, title in INCIDENTS:
        day = (now - timedelta(days=days_ago)).replace(hour=0, minute=0, second=0, microsecond=0)
        started = day + timedelta(hours=hour)
        resolved = started + timedelta(minutes=minutes)
        db.add(Incident(system=systems[code], title=title, started_at=started, resolved_at=resolved))
        activity.record(
            db, started, "incident", f"Incident opened on {code}: {title}", severity="critical", system_code=code
        )
        activity.record(
            db,
            resolved,
            "incident",
            f"Incident on {code} resolved after {minutes:.1f} min",
            severity="ok",
            system_code=code,
        )
        if days_ago == INCIDENTS[-1][1]:  # the latest one also shows up in the notification log
            notify.queue(
                db,
                event="firing",
                severity="critical",
                title=f"FIRING: {title}",
                text=f"*{code}* is down.",
                at=started,
                status="dry_run",
            )
            notify.queue(
                db,
                event="incident",
                severity="ok",
                title=f"Incident on {code} resolved",
                text=f"*{code}* is operational again. Time to recovery: {minutes:.1f} min.",
                at=resolved,
                status="dry_run",
            )


def add_rollout_history(
    db: AsyncSession, systems: dict[str, QcSystem], releases: dict[tuple[str, str], Release], now: datetime
) -> None:
    operator, admin = USERS[1][1], USERS[0][1]
    order = ["qc-lab-01", "qc-inn-01", "qc-inn-02", "qc-inn-03"]

    # 12 days ago: the November OS image went through canary, approval and three waves.
    started = now - timedelta(days=12, hours=3)
    done = Rollout(
        release=releases[("control_pc", "2026.11.2")],
        status="completed",
        current_wave=3,
        message="All 4 nodes run 2026.11.2",
        started_by=operator,
        approved_by=admin,
        created_at=started,
        finished_at=started + timedelta(minutes=50),
    )
    for wave, code in enumerate(order):
        node = next(n for n in systems[code].nodes if n.kind == "control_pc")
        at = started + timedelta(minutes=wave * 12)
        done.steps.append(
            RolloutStep(
                node=node,
                wave=wave,
                status="done",
                from_version="2026.11.1",
                detail="Healthy on 2026.11.2",
                started_at=at,
                finished_at=at + timedelta(minutes=4),
            )
        )
    db.add(done)
    activity.record(
        db, done.finished_at, "rollout", "Rollout of control_pc 2026.11.2 completed", severity="ok", actor=operator
    )

    # 5 days ago: a gateware release candidate failed on the canary and was rolled back automatically.
    started = now - timedelta(days=5, hours=6)
    failed = Rollout(
        release=releases[("fpga_controller", "8.1.0-rc1")],
        status="rolled_back",
        current_wave=0,
        message="Stopped: qc-lab-01-fpga failed its health check and was rolled back",
        started_by=operator,
        created_at=started,
        finished_at=started + timedelta(minutes=2),
    )
    for wave, code in enumerate(order):
        node = next(n for n in systems[code].nodes if n.kind == "fpga_controller")
        if wave == 0:
            step = RolloutStep(
                node=node,
                wave=0,
                status="rolled_back",
                from_version="8.0.4",
                started_at=started,
                finished_at=started + timedelta(minutes=2),
                detail="Health check failed: core device does not answer RPC after the gateware "
                "flash. Rolled back to 8.0.4.",
            )
        else:
            step = RolloutStep(
                node=node, wave=wave, status="skipped", from_version="8.0.4", detail="Not started: rollout stopped"
            )
        failed.steps.append(step)
    db.add(failed)
    activity.record(
        db,
        failed.finished_at,
        "rollout",
        "Rollout of fpga_controller 8.1.0-rc1 rolled back",
        severity="critical",
        actor=operator,
    )


async def add_backup_history(db: AsyncSession, now: datetime) -> None:
    """Run the real backup scheduler hour by hour over the last 35 days (backups, retention, restore tests)."""
    start = (now - timedelta(days=35)).replace(hour=2, minute=0, second=0, microsecond=0)
    jobs = []
    for name, kind, description, interval, keep_daily, keep_weekly in BACKUP_JOBS:
        # Restore tests run one hour after the backups.
        job = BackupJob(
            name=name,
            kind=kind,
            description=description,
            interval_hours=interval,
            keep_daily=keep_daily,
            keep_weekly=keep_weekly,
            last_restore_test_at=start - timedelta(hours=23),
        )
        db.add(job)
        jobs.append(job)
    await db.flush()

    # Three days ago a config archive got corrupted on storage; the next restore test catches it.
    corrupt_at = (now - timedelta(days=3)).replace(hour=3, minute=0, second=0, microsecond=0)
    ts = start
    while ts <= now:
        if ts == corrupt_at:
            await corrupt_latest_backup(db, jobs[1])
        await backups.run_due(db, jobs, ts)
        ts += timedelta(hours=1)


async def corrupt_latest_backup(db: AsyncSession, job: BackupJob) -> None:
    backup = await db.scalar(
        select(Backup).where(Backup.job_id == job.id, Backup.status == "ok").order_by(Backup.created_at.desc()).limit(1)
    )
    data = bytearray(backup.artifact)
    data[len(data) // 2] ^= 0xFF  # one flipped byte, like a bad disk sector
    backup.artifact = bytes(data)


async def reset_demo(db: AsyncSession) -> None:
    """Delete everything and seed again (admin button "Reset demo")."""
    for table in reversed(Base.metadata.sorted_tables):
        await db.execute(delete(table))
    await db.commit()
    db.expunge_all()  # forget the deleted objects; new rows may get the same primary keys
    await seed_demo(db)


async def main() -> None:
    async with SessionLocal() as db:
        created = await seed_demo(db)
    print("Demo data created." if created else "Database already has data, nothing to do.")


if __name__ == "__main__":
    asyncio.run(main())
