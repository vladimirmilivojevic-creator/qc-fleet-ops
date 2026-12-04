"""Staged, semi-automatic updates.

1. Canary: the node on the lab system is updated first (install + reboot, then health checks).
2. If the canary is healthy, the rollout waits for an operator to approve ("semi-automatic").
3. Then one production system per wave. If a post-update health check fails, that node is
   rolled back to its previous version automatically and the rollout stops.

The Ansible playbook infra/ansible/playbooks/update-control-pcs.yml does the same on real machines
(serial: canary first, then batches; a failed health check triggers the rescue/rollback block).
"""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import activity, domain, simulator
from app.models import Fault, Node, Release, Rollout, RolloutStep

UPDATE_TICKS = 2  # install + reboot
VERIFY_TICKS = 2  # post-update health checks before we trust the node
ACTIVE = ("canary", "awaiting_approval", "rolling")

# What the post-update health check reports when a release breaks a node.
FAILURE_REASON = {
    "control_pc": "systemd unit artiq_master failed to start after reboot",
    "fpga_controller": "core device does not answer RPC after the gateware flash",
    "switch": "uplink port did not come back after the firmware reload",
    "pdu": "SNMP agent did not come back after the firmware update",
}


class RolloutError(Exception):
    pass


async def start(db: AsyncSession, release: Release, actor: str, tick: int, ts: datetime) -> Rollout:
    if await db.scalar(select(Rollout.id).where(Rollout.status.in_(ACTIVE))):
        raise RolloutError("Another rollout is still running. Finish or abort it first.")
    nodes = (
        await db.scalars(select(Node).options(selectinload(Node.system)).where(Node.kind == release.component))
    ).all()
    targets = {n.id: n for n in nodes if n.version != release.version}
    if not targets:
        raise RolloutError(f"Every {release.component} already runs {release.version}.")

    waves = domain.plan_waves([(n.id, n.system.code, n.system.role) for n in targets.values()])
    rollout = Rollout(
        release=release,
        status="canary",
        current_wave=0,
        started_by=actor,
        created_at=ts,
        message="Updating the canary node",
    )
    for wave_no, node_ids in enumerate(waves):
        for node_id in node_ids:
            node = targets[node_id]
            rollout.steps.append(
                RolloutStep(node=node, wave=wave_no, status="pending", from_version=node.version, phase_tick=tick)
            )
    db.add(rollout)
    canary = targets[waves[0][0]]
    activity.record(
        db,
        ts,
        "rollout",
        f"Rollout of {release.component} {release.version} started, canary {canary.hostname}",
        actor=actor,
    )
    return rollout


def advance(db: AsyncSession, rollout: Rollout | None, faults: list[Fault], tick: int, ts: datetime) -> None:
    """Move the active rollout one tick forward."""
    if rollout is None or rollout.status not in ("canary", "rolling"):
        return
    wave = [s for s in rollout.steps if s.wave == rollout.current_wave]
    for step in wave:
        advance_step(rollout.release, step, faults, tick, ts)

    last_wave = max(s.wave for s in rollout.steps)
    if any(s.status == "rolled_back" for s in wave):
        failed = next(s for s in wave if s.status == "rolled_back")
        finish(
            db,
            rollout,
            "rolled_back",
            f"Stopped: {failed.node.hostname} failed its health check and was rolled back",
            ts,
        )
    elif all(s.status == "done" for s in wave):
        if rollout.current_wave == last_wave:
            finish(db, rollout, "completed", f"All {len(rollout.steps)} nodes run {rollout.release.version}", ts)
        elif rollout.current_wave == 0:
            rollout.status, rollout.message = "awaiting_approval", "Canary is healthy. Waiting for approval."
            activity.record(
                db,
                ts,
                "rollout",
                f"Canary healthy on {rollout.release.version}: waiting for approval",
                notify_text=f"Canary `{wave[0].node.hostname}` passed its health checks. "
                "Approve the rollout in the dashboard.",
            )
        else:
            rollout.current_wave += 1
            rollout.message = f"Wave {rollout.current_wave} of {last_wave}"


def advance_step(release: Release, step: RolloutStep, faults: list[Fault], tick: int, ts: datetime) -> None:
    node = step.node
    if step.status == "pending":
        step.status, step.phase_tick, step.started_at = "updating", tick, ts
        step.detail = "Installing and rebooting"
        node.status = "maintenance"
    elif step.status == "updating" and tick - step.phase_tick >= UPDATE_TICKS:
        node.version = release.version
        step.status, step.phase_tick, step.detail = "verifying", tick, "Running post-update health checks"
    elif step.status == "verifying" and tick - step.phase_tick >= VERIFY_TICKS:
        reachable = simulator.read_node(node, tick, faults).up
        node.status = "up" if reachable else "down"
        step.finished_at = ts
        if reachable and not release.fails_health_check:
            step.status, step.detail = "done", f"Healthy on {release.version}"
            return
        reason = FAILURE_REASON[node.kind] if reachable else "node unreachable after reboot"
        node.version = step.from_version  # automatic rollback to the previous version
        step.status = "rolled_back"
        step.detail = f"Health check failed: {reason}. Rolled back to {step.from_version}."


def finish(db: AsyncSession, rollout: Rollout, status: str, message: str, ts: datetime) -> None:
    rollout.status, rollout.message, rollout.finished_at = status, message, ts
    for step in rollout.steps:
        if step.status == "pending":
            step.status, step.detail = "skipped", "Not started: rollout stopped"
    ok = status == "completed"
    activity.record(
        db,
        ts,
        "rollout",
        f"Rollout of {rollout.release.component} {rollout.release.version} {status.replace('_', ' ')}",
        severity="ok" if ok else "critical",
        notify_text=message,
    )


def approve(db: AsyncSession, rollout: Rollout, actor: str, ts: datetime) -> None:
    if rollout.status != "awaiting_approval":
        raise RolloutError("Only a rollout waiting for approval can be approved.")
    rollout.status, rollout.current_wave, rollout.approved_by = "rolling", 1, actor
    rollout.message = f"Wave 1 of {max(s.wave for s in rollout.steps)}"
    activity.record(db, ts, "rollout", f"Rollout of {rollout.release.version} approved for the fleet", actor=actor)


def abort(db: AsyncSession, rollout: Rollout, actor: str, ts: datetime) -> None:
    """Stop and put every node that was touched back on its previous version."""
    if rollout.status not in ACTIVE:
        raise RolloutError("This rollout is not running.")
    for step in rollout.steps:
        if step.status in ("updating", "verifying", "done"):
            step.node.version, step.node.status = step.from_version, "up"
            step.status, step.detail, step.finished_at = "rolled_back", f"Aborted: back on {step.from_version}", ts
    rollout.status, rollout.message, rollout.finished_at = "aborted", f"Aborted by {actor}", ts
    for step in rollout.steps:
        if step.status == "pending":
            step.status, step.detail = "skipped", "Not started: rollout aborted"
    activity.record(db, ts, "rollout", f"Rollout of {rollout.release.version} aborted", severity="warning", actor=actor)
