"""Releases and staged rollouts (canary, approval, waves, rollback)."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app import clock, notify, rollouts
from app.deps import DB, CurrentUser, Operator, advance_clock
from app.models import Node, Release, Rollout, RolloutStep
from app.schemas import ReleaseOut, RolloutCreate, RolloutOut, RolloutStepOut

router = APIRouter(prefix="/api", tags=["updates"], dependencies=[Depends(advance_clock)])

ROLLOUT_OPTIONS = [
    selectinload(Rollout.release),
    selectinload(Rollout.steps).selectinload(RolloutStep.node).selectinload(Node.system),
]


def rollout_out(rollout: Rollout) -> RolloutOut:
    return RolloutOut(
        id=rollout.id,
        release=ReleaseOut.model_validate(rollout.release),
        status=rollout.status,
        current_wave=rollout.current_wave,
        message=rollout.message,
        started_by=rollout.started_by,
        approved_by=rollout.approved_by,
        created_at=rollout.created_at,
        finished_at=rollout.finished_at,
        steps=[
            RolloutStepOut(
                id=s.id,
                wave=s.wave,
                node_hostname=s.node.hostname,
                system_code=s.node.system.code,
                status=s.status,
                from_version=s.from_version,
                detail=s.detail,
                started_at=s.started_at,
                finished_at=s.finished_at,
            )
            for s in rollout.steps
        ],
    )


async def get_rollout(db: DB, rollout_id: int) -> Rollout:
    rollout = await db.get(Rollout, rollout_id, options=ROLLOUT_OPTIONS)
    if rollout is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rollout not found")
    return rollout


@router.get("/releases")
async def releases(db: DB, user: CurrentUser) -> list[ReleaseOut]:
    """Releases with how many nodes of that kind already run them."""
    totals = dict((await db.execute(select(Node.kind, func.count()).group_by(Node.kind))).all())
    on_version = dict(
        ((kind, version), count)
        for kind, version, count in (
            await db.execute(select(Node.kind, Node.version, func.count()).group_by(Node.kind, Node.version))
        ).all()
    )
    rows = await db.scalars(select(Release).order_by(Release.component, Release.created_at.desc()))
    out = []
    for release in rows:
        item = ReleaseOut.model_validate(release)
        item.nodes_total = totals.get(release.component, 0)
        item.nodes_on_version = on_version.get((release.component, release.version), 0)
        out.append(item)
    return out


@router.get("/rollouts")
async def list_rollouts(db: DB, user: CurrentUser, limit: int = Query(10, ge=1, le=50)) -> list[RolloutOut]:
    rows = await db.scalars(select(Rollout).options(*ROLLOUT_OPTIONS).order_by(Rollout.created_at.desc()).limit(limit))
    return [rollout_out(r) for r in rows]


@router.post("/rollouts", status_code=status.HTTP_201_CREATED)
async def start_rollout(body: RolloutCreate, db: DB, user: Operator) -> RolloutOut:
    release = await db.get(Release, body.release_id)
    if release is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Release not found")
    state = await clock.get_state(db)
    try:
        rollout = await rollouts.start(db, release, user.full_name, state.tick, state.clock)
    except rollouts.RolloutError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await db.commit()
    return rollout_out(await get_rollout(db, rollout.id))


@router.post("/rollouts/{rollout_id}/approve")
async def approve(rollout_id: int, db: DB, user: Operator) -> RolloutOut:
    """The semi-automatic gate: after a healthy canary, a person decides to update the production systems."""
    return await change_rollout(db, rollout_id, user.full_name, rollouts.approve)


@router.post("/rollouts/{rollout_id}/abort")
async def abort(rollout_id: int, db: DB, user: Operator) -> RolloutOut:
    """Stop the rollout and put every updated node back on its previous version."""
    return await change_rollout(db, rollout_id, user.full_name, rollouts.abort)


async def change_rollout(db: DB, rollout_id: int, actor: str, action) -> RolloutOut:
    rollout = await get_rollout(db, rollout_id)
    now = (await clock.get_state(db)).clock
    try:
        action(db, rollout, actor, now)
    except rollouts.RolloutError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await db.commit()
    await notify.deliver_queued(db)
    return rollout_out(rollout)
