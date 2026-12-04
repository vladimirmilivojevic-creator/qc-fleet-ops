"""Backup jobs, backup catalog (kept and pruned) and restore tests."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from app import backups, clock, notify
from app.deps import DB, CurrentUser, Operator, advance_clock
from app.models import Backup, BackupJob, RestoreTest
from app.schemas import BackupJobOut, BackupOut, RestoreTestOut

router = APIRouter(prefix="/api", tags=["backups"], dependencies=[Depends(advance_clock)])


def backup_out(backup: Backup) -> BackupOut:
    out = BackupOut.model_validate(backup)
    out.file_count = len(backup.manifest.get("files", {}))
    return out


def restore_test_out(test: RestoreTest, job_name: str) -> RestoreTestOut:
    return RestoreTestOut(
        id=test.id,
        job_name=job_name,
        backup_id=test.backup_id,
        started_at=test.started_at,
        duration_ms=test.duration_ms,
        passed=test.passed,
        checks=test.checks,
    )


async def get_job(db: DB, job_id: int) -> BackupJob:
    job = await db.get(BackupJob, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Backup job not found")
    return job


@router.get("/backup-jobs")
async def backup_jobs(db: DB, user: CurrentUser) -> list[BackupJobOut]:
    out = []
    for job in await db.scalars(select(BackupJob).order_by(BackupJob.id)):
        item = BackupJobOut.model_validate(job)
        counts = await backups.backup_counts(db, job.id)
        item.kept, item.pruned = counts.get("ok", 0), counts.get("pruned", 0)
        last = await db.scalar(
            select(Backup).where(Backup.job_id == job.id).order_by(Backup.created_at.desc()).limit(1)
        )
        test = await db.scalar(
            select(RestoreTest).where(RestoreTest.job_id == job.id).order_by(RestoreTest.started_at.desc()).limit(1)
        )
        item.last_backup = backup_out(last) if last else None
        item.last_restore_test = restore_test_out(test, job.name) if test else None
        out.append(item)
    return out


@router.get("/backup-jobs/{job_id}/backups")
async def job_backups(job_id: int, db: DB, user: CurrentUser, limit: int = Query(40, ge=1, le=200)) -> list[BackupOut]:
    """The catalog, newest first. Pruned rows stay as a record; only their archive is deleted."""
    await get_job(db, job_id)
    rows = await db.scalars(
        select(Backup).where(Backup.job_id == job_id).order_by(Backup.created_at.desc()).limit(limit)
    )
    return [backup_out(b) for b in rows]


@router.post("/backup-jobs/{job_id}/run", status_code=status.HTTP_201_CREATED)
async def run_backup(job_id: int, db: DB, user: Operator) -> BackupOut:
    job = await get_job(db, job_id)
    backup = await backups.run_backup(db, job, (await clock.get_state(db)).clock, actor=user.full_name)
    await db.commit()
    return backup_out(backup)


@router.post("/backup-jobs/{job_id}/restore-test", status_code=status.HTTP_201_CREATED)
async def run_restore_test(job_id: int, db: DB, user: Operator) -> RestoreTestOut:
    job = await get_job(db, job_id)
    test = await backups.run_restore_test(db, job, (await clock.get_state(db)).clock, actor=user.full_name)
    if test is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This job has no backup to restore yet")
    await db.commit()
    await notify.deliver_queued(db)
    return restore_test_out(test, job.name)


@router.get("/restore-tests")
async def restore_tests(db: DB, user: CurrentUser, limit: int = Query(20, ge=1, le=100)) -> list[RestoreTestOut]:
    jobs = {j.id: j.name for j in await db.scalars(select(BackupJob))}
    rows = await db.scalars(
        select(RestoreTest).order_by(RestoreTest.started_at.desc(), RestoreTest.id.desc()).limit(limit)
    )
    return [restore_test_out(t, jobs[t.job_id]) for t in rows]
