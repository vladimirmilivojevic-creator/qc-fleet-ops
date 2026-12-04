"""Backup jobs with a retention policy, and restore tests.

A backup is a real tar.gz archive with a manifest (sha256 and size of every file).
A restore test opens the newest archive like a restore would and verifies it:
archive checksum, every file against the manifest, and for the database snapshot the row counts.
A backup that has never been restored is only a hope; the restore test turns it into a fact.
"""

import hashlib
import io
import json
import tarfile
import time
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import activity, domain
from app.models import AlertRule, Backup, BackupJob, Node, QcSystem, Release, RestoreTest

RESTORE_TEST_EVERY = timedelta(hours=24)
SNAPSHOT_TABLES = {"systems": QcSystem, "nodes": Node, "alert_rules": AlertRule, "releases": Release}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_archive(files: dict[str, bytes]) -> tuple[bytes, dict[str, Any]]:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    manifest = {"files": {name: {"sha256": sha256(data), "size": len(data)} for name, data in files.items()}}
    return buffer.getvalue(), manifest


def check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "ok": ok, "detail": detail}


def verify_archive(artifact: bytes | None, expected_sha256: str, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """The restore test itself: returns a list of {name, ok, detail} checks."""
    data = artifact or b""
    actual = sha256(data)
    checks = [
        check(
            "Archive checksum matches the catalog",
            actual == expected_sha256,
            f"sha256 {actual[:12]}… (catalog {expected_sha256[:12]}…)",
        )
    ]
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            restored = {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}
    except (tarfile.TarError, OSError, EOFError) as exc:
        checks.append(check("Archive extracts", False, f"cannot open archive: {exc}"))
        return checks
    checks.append(check("Archive extracts", True, f"{len(restored)} files restored"))

    expected = manifest["files"]
    bad = [name for name, meta in expected.items() if sha256(restored.get(name, b"")) != meta["sha256"]]
    detail = f"{len(expected) - len(bad)}/{len(expected)} files match" + (f", first bad: {bad[0]}" if bad else "")
    checks.append(check("Every file matches its manifest checksum", not bad, detail))

    if "rows" in manifest:
        counts = {table: len(json.loads(restored.get(f"{table}.json", b"[]"))) for table in manifest["rows"]}
        detail = ", ".join(f"{table}={n}" for table, n in counts.items())
        checks.append(check("Database snapshot loads with the expected row counts", counts == manifest["rows"], detail))
    return checks


# ---------------------------------------------------------------- what each job backs up


async def collect_files(db: AsyncSession, job: BackupJob, ts: datetime) -> tuple[dict[str, bytes], dict[str, int]]:
    """Files to put into the archive, plus row counts for database snapshots."""
    if job.kind == "database":
        files, rows = {}, {}
        for table, model in SNAPSHOT_TABLES.items():
            records = [
                {c.key: getattr(obj, c.key) for c in model.__mapper__.column_attrs}
                for obj in await db.scalars(select(model).order_by(model.id))
            ]
            files[f"{table}.json"] = json.dumps(records, default=str, indent=1).encode()
            rows[table] = len(records)
        return files, rows

    kind = "control_pc" if job.kind == "control_pc_configs" else "switch"
    nodes = await db.scalars(select(Node).where(Node.kind == kind).order_by(Node.hostname))
    files = {}
    for node in nodes:
        files.update(config_files(node, ts))
    return files, {}


def config_files(node: Node, ts: datetime) -> dict[str, bytes]:
    """Configuration a real backup would copy from the machine (generated here for the simulated fleet)."""
    host = node.hostname
    if node.kind == "switch":
        running = (
            f"hostname {host}\n!\nvlan 10\n name qc-control\nvlan 20\n name qc-instruments\nvlan 99\n name mgmt\n!\n"
            f"interface mgmt0\n ip address {node.ip_address}/24\n!\nntp server 10.20.0.1\n"
            f"! firmware {node.version}, saved {ts:%Y-%m-%d %H:%M} UTC\n"
        )
        return {f"{host}/running-config.txt": running.encode()}
    calibration = {
        "system": host.rsplit("-", 1)[0],
        "date": f"{ts:%Y-%m-%d}",
        "ion": "40Ca+",
        "axial_trap_frequency_khz": 1000 + ts.day % 7,
        "pi_time_us": round(10 + (ts.day % 5) * 0.1, 2),
    }
    return {
        f"{host}/etc/chrony/chrony.conf": b"server 10.20.0.1 iburst\nmakestep 1.0 3\nrtcsync\n",
        f"{host}/opt/artiq/device_db.py": f"# device database of {host}\ncore_addr = '{node.ip_address}'\n".encode(),
        f"{host}/var/lib/qc/calibration.json": json.dumps(calibration, indent=1).encode(),
    }


# ---------------------------------------------------------------- running jobs


async def run_backup(db: AsyncSession, job: BackupJob, ts: datetime, actor: str | None = None) -> Backup:
    files, rows = await collect_files(db, job, ts)
    artifact, manifest = build_archive(files)
    if rows:
        manifest["rows"] = rows
    backup = Backup(
        job_id=job.id,
        created_at=ts,
        status="ok",
        size_bytes=len(artifact),
        sha256=sha256(artifact),
        manifest=manifest,
        artifact=artifact,
    )
    db.add(backup)
    job.last_run_at = ts
    await db.flush()
    pruned = await apply_retention(db, job)
    if actor:  # scheduled runs are visible on the Backups page; the activity feed shows manual ones
        activity.record(
            db,
            ts,
            "backup",
            f"Backup '{job.name}': {len(files)} files, {len(artifact) / 1024:.1f} KB, retention pruned {pruned}",
            actor=actor,
        )
    return backup


async def apply_retention(db: AsyncSession, job: BackupJob) -> int:
    """Mark backups outside the policy as pruned and drop their archive. Returns how many were pruned."""
    current = (
        await db.execute(select(Backup.id, Backup.created_at).where(Backup.job_id == job.id, Backup.status == "ok"))
    ).all()
    keep = domain.retention_keep([(row.id, row.created_at) for row in current], job.keep_daily, job.keep_weekly)
    to_prune = [row.id for row in current if row.id not in keep]
    if to_prune:
        await db.execute(
            update(Backup).where(Backup.id.in_(to_prune)).values(status="pruned", artifact=None),
            execution_options={"synchronize_session": False},
        )
    return len(to_prune)


async def run_restore_test(
    db: AsyncSession, job: BackupJob, ts: datetime, actor: str | None = None
) -> RestoreTest | None:
    backup = await db.scalar(
        select(Backup).where(Backup.job_id == job.id, Backup.status == "ok").order_by(Backup.created_at.desc()).limit(1)
    )
    if backup is None:
        return None
    started = time.perf_counter()
    checks = verify_archive(backup.artifact, backup.sha256, backup.manifest)
    passed = all(c["ok"] for c in checks)
    test = RestoreTest(
        job_id=job.id,
        backup_id=backup.id,
        started_at=ts,
        passed=passed,
        checks=checks,
        duration_ms=round((time.perf_counter() - started) * 1000, 2),
    )
    db.add(test)
    backup.verified = passed
    job.last_restore_test_at = ts
    if not passed:
        failed = next(c for c in checks if not c["ok"])
        activity.record(
            db,
            ts,
            "backup",
            f"Restore test FAILED for '{job.name}' (backup #{backup.id})",
            severity="critical",
            actor=actor,
            notify_text=f"{failed['name']}: {failed['detail']}. Take a new backup and investigate storage.",
        )
    elif actor:
        activity.record(
            db, ts, "backup", f"Restore test passed for '{job.name}' (backup #{backup.id})", severity="ok", actor=actor
        )
    return test


async def run_due(db: AsyncSession, jobs: list[BackupJob], ts: datetime) -> None:
    """Scheduler, called every tick. Like anacron: a run missed while nothing was running happens once on catch-up."""
    for job in jobs:
        if job.last_run_at is None or ts - job.last_run_at >= timedelta(hours=job.interval_hours):
            await run_backup(db, job, ts)
        if job.last_restore_test_at is None or ts - job.last_restore_test_at >= RESTORE_TEST_EVERY:
            await run_restore_test(db, job, ts)


async def backup_counts(db: AsyncSession, job_id: int) -> dict[str, int]:
    rows = await db.execute(select(Backup.status, func.count()).where(Backup.job_id == job_id).group_by(Backup.status))
    return {status: count for status, count in rows.all()}
