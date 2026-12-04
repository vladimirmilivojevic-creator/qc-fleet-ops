"""Database tables.

Inventory:  QcSystem (one quantum computer, two 19-inch racks) -> Node (control PC, FPGA controller, switch, PDU)
Monitoring: MetricSample, AlertRule, Alert (one state machine per rule and node), Incident, Notification
Updates:    Release -> Rollout -> RolloutStep (canary first, then one system per wave)
Backups:    BackupJob -> Backup -> RestoreTest
Simulation: SimState (the simulated clock), Fault (injected problems), Event (activity log)
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, UTCDateTime, utcnow

ROLES = ("admin", "operator", "viewer")
NODE_KINDS = ("control_pc", "fpga_controller", "switch", "pdu")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))  # admin | operator | viewer
    password_hash: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class QcSystem(Base):
    """One quantum computer in the data center."""

    __tablename__ = "systems"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)  # e.g. qc-inn-01
    name: Mapped[str] = mapped_column(String(120))
    model: Mapped[str] = mapped_column(String(200))
    location: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))  # production | lab (the lab system hosts the canary)

    nodes: Mapped[list["Node"]] = relationship(back_populates="system", order_by="Node.rack_unit.desc()")


class Node(Base):
    """A machine we monitor and update: control PC, FPGA controller, network switch or PDU."""

    __tablename__ = "nodes"

    id: Mapped[int] = mapped_column(primary_key=True)
    system_id: Mapped[int] = mapped_column(ForeignKey("systems.id"))
    hostname: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(120))
    rack: Mapped[str] = mapped_column(String(10))
    rack_unit: Mapped[int] = mapped_column(Integer)
    ip_address: Mapped[str] = mapped_column(String(45))
    version: Mapped[str] = mapped_column(String(40))  # OS image, gateware or firmware version
    status: Mapped[str] = mapped_column(String(20), default="up")  # up | down | maintenance
    last_check_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    last_values: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)

    system: Mapped[QcSystem] = relationship(back_populates="nodes")


class MetricSample(Base):
    __tablename__ = "metric_samples"
    __table_args__ = (Index("ix_metric_samples_node_ts", "node_id", "ts"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id"))
    ts: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    values: Mapped[dict[str, float]] = mapped_column(JSON)


class AlertRule(Base):
    """Threshold rule, e.g. "rack inlet temperature > 23.5 °C for 3 checks"."""

    __tablename__ = "alert_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    node_kind: Mapped[str | None] = mapped_column(String(30))  # None = applies to every node
    metric: Mapped[str] = mapped_column(String(40))
    operator: Mapped[str] = mapped_column(String(2))  # ">" or "<"
    threshold: Mapped[float] = mapped_column(Float)
    severity: Mapped[str] = mapped_column(String(10))  # warning | critical (critical = system cannot run jobs)
    for_checks: Mapped[int] = mapped_column(Integer, default=3)  # bad checks in a row before it fires
    clear_checks: Mapped[int] = mapped_column(Integer, default=3)  # good checks in a row before it clears
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str] = mapped_column(Text, default="")


class Alert(Base):
    """State of one rule on one node: ok -> pending -> firing -> ok, plus a flapping flag."""

    __tablename__ = "alerts"
    __table_args__ = (UniqueConstraint("rule_id", "node_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[int] = mapped_column(ForeignKey("alert_rules.id"))
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id"))
    state: Mapped[str] = mapped_column(String(10), default="ok")
    flapping: Mapped[bool] = mapped_column(Boolean, default=False)
    consecutive_bad: Mapped[int] = mapped_column(Integer, default=0)
    consecutive_good: Mapped[int] = mapped_column(Integer, default=0)
    changes: Mapped[list[int]] = mapped_column(JSON, default=list)  # check numbers of recent fire/resolve changes
    last_value: Mapped[float | None] = mapped_column(Float)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # when it last started firing
    updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    acknowledged_by: Mapped[str | None] = mapped_column(String(200))
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    rule: Mapped[AlertRule] = relationship()
    node: Mapped[Node] = relationship()


class Incident(Base):
    """A system is down while at least one critical alert on it is firing."""

    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(primary_key=True)
    system_id: Mapped[int] = mapped_column(ForeignKey("systems.id"))
    title: Mapped[str] = mapped_column(String(300))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    system: Mapped[QcSystem] = relationship()


class Notification(Base):
    """Outbox: messages are queued inside the transaction and delivered after commit."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel: Mapped[str] = mapped_column(String(20))  # slack | discord
    event: Mapped[str] = mapped_column(String(30))  # firing | resolved | flapping | stable | rollout | backup | test
    severity: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(300))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(10), default="queued")  # queued | sending | sent | dry_run | failed
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)


class Release(Base):
    __tablename__ = "releases"
    __table_args__ = (UniqueConstraint("component", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    component: Mapped[str] = mapped_column(String(30))  # node kind it is for
    version: Mapped[str] = mapped_column(String(40))
    notes: Mapped[str] = mapped_column(Text, default="")
    # Demo switch: this build fails its post-update health check, so the rollback can be watched.
    fails_health_check: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Rollout(Base):
    __tablename__ = "rollouts"

    id: Mapped[int] = mapped_column(primary_key=True)
    release_id: Mapped[int] = mapped_column(ForeignKey("releases.id"))
    # canary -> awaiting_approval -> rolling -> completed, or rolled_back / aborted
    status: Mapped[str] = mapped_column(String(20))
    current_wave: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(String(300), default="")
    started_by: Mapped[str] = mapped_column(String(200))
    approved_by: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    release: Mapped[Release] = relationship()
    steps: Mapped[list["RolloutStep"]] = relationship(
        back_populates="rollout", order_by=lambda: (RolloutStep.wave, RolloutStep.id)
    )


class RolloutStep(Base):
    __tablename__ = "rollout_steps"

    id: Mapped[int] = mapped_column(primary_key=True)
    rollout_id: Mapped[int] = mapped_column(ForeignKey("rollouts.id"))
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id"))
    wave: Mapped[int] = mapped_column(Integer)  # 0 = canary
    # pending -> updating -> verifying -> done, or rolled_back / skipped
    status: Mapped[str] = mapped_column(String(20), default="pending")
    from_version: Mapped[str] = mapped_column(String(40))
    phase_tick: Mapped[int] = mapped_column(Integer, default=0)  # tick when the current phase started
    detail: Mapped[str] = mapped_column(String(300), default="")
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    rollout: Mapped[Rollout] = relationship(back_populates="steps")
    node: Mapped[Node] = relationship()


class BackupJob(Base):
    __tablename__ = "backup_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(30))  # database | control_pc_configs | switch_configs
    description: Mapped[str] = mapped_column(Text, default="")
    interval_hours: Mapped[int] = mapped_column(Integer)
    keep_daily: Mapped[int] = mapped_column(Integer)
    keep_weekly: Mapped[int] = mapped_column(Integer)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_restore_test_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Backup(Base):
    __tablename__ = "backups"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("backup_jobs.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(10), default="ok")  # ok | pruned
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON)  # file name -> sha256/size, plus row counts
    artifact: Mapped[bytes | None] = mapped_column(LargeBinary)  # tar.gz; removed when pruned
    verified: Mapped[bool | None] = mapped_column(Boolean)  # result of the last restore test of this backup

    job: Mapped[BackupJob] = relationship()


class RestoreTest(Base):
    __tablename__ = "restore_tests"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("backup_jobs.id"), index=True)
    backup_id: Mapped[int] = mapped_column(ForeignKey("backups.id"))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    duration_ms: Mapped[float] = mapped_column(Float)
    passed: Mapped[bool] = mapped_column(Boolean)
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSON)  # [{name, ok, detail}]

    job: Mapped[BackupJob] = relationship()


class SimState(Base):
    """The simulated clock. One row; requests claim new ticks with a conditional UPDATE."""

    __tablename__ = "sim_state"

    id: Mapped[int] = mapped_column(primary_key=True)
    tick: Mapped[int] = mapped_column(Integer, default=0)
    clock: Mapped[datetime] = mapped_column(UTCDateTime)


class Fault(Base):
    """A problem injected into the simulation (the "simulated outage" button creates these)."""

    __tablename__ = "faults"

    id: Mapped[int] = mapped_column(primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id"))
    kind: Mapped[str] = mapped_column(String(30))  # unreachable | clock_unlock | overheat | port_flap
    start_tick: Mapped[int] = mapped_column(Integer)
    end_tick: Mapped[int] = mapped_column(Integer, index=True)
    label: Mapped[str] = mapped_column(String(200))


class Event(Base):
    """Activity log shown on the dashboard."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    kind: Mapped[str] = mapped_column(String(20))  # alert | incident | rollout | backup | simulation | user
    severity: Mapped[str] = mapped_column(String(10), default="info")  # info | warning | critical | ok
    message: Mapped[str] = mapped_column(String(400))
    system_code: Mapped[str | None] = mapped_column(String(40))
    actor: Mapped[str | None] = mapped_column(String(200))
