"""Request and response models (Pydantic v2)."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- auth


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(ORM):
    id: int
    email: str
    full_name: str
    role: str


# ---------------------------------------------------------------- fleet


class NodeOut(ORM):
    id: int
    hostname: str
    kind: str
    model: str
    rack: str
    rack_unit: int
    ip_address: str
    version: str
    status: str
    last_check_at: datetime | None
    latency_ms: float | None
    last_values: dict[str, float]
    health_check: str = ""


class SystemOut(ORM):
    id: int
    code: str
    name: str
    model: str
    location: str
    role: str
    status: str = "operational"
    active_alerts: int = 0
    nodes: list[NodeOut]


class FleetOut(BaseModel):
    clock: datetime
    tick: int
    tick_seconds: float
    outage_running: bool
    firing_alerts: int
    open_incidents: int
    systems: list[SystemOut]


class EventOut(ORM):
    id: int
    ts: datetime
    kind: str
    severity: str
    message: str
    system_code: str | None
    actor: str | None


class MetricSampleOut(ORM):
    ts: datetime
    values: dict[str, float]


class IncidentOut(BaseModel):
    id: int
    system_code: str
    title: str
    started_at: datetime
    resolved_at: datetime | None
    duration_minutes: float | None


class SystemDetailOut(SystemOut):
    uptime_24h: float
    uptime_7d: float
    uptime_30d: float
    mttr_minutes_30d: float | None
    incidents: list[IncidentOut]


# ---------------------------------------------------------------- alerts


class AlertRuleOut(ORM):
    id: int
    name: str
    node_kind: str | None
    metric: str
    operator: str
    threshold: float
    severity: str
    for_checks: int
    clear_checks: int
    enabled: bool
    description: str


class AlertRuleUpdate(BaseModel):
    threshold: float | None = None
    for_checks: int | None = Field(default=None, ge=1, le=60)
    clear_checks: int | None = Field(default=None, ge=1, le=60)
    enabled: bool | None = None


class AlertOut(BaseModel):
    id: int
    state: str
    flapping: bool
    severity: str
    rule_name: str
    metric: str
    operator: str
    threshold: float
    last_value: float | None
    node_hostname: str
    system_code: str
    started_at: datetime | None
    updated_at: datetime | None
    acknowledged_by: str | None


class NotificationOut(ORM):
    id: int
    channel: str
    event: str
    severity: str
    title: str
    status: str
    error: str | None
    payload: dict[str, Any]
    created_at: datetime


# ---------------------------------------------------------------- updates


class ReleaseOut(ORM):
    id: int
    component: str
    version: str
    notes: str
    fails_health_check: bool
    created_at: datetime
    nodes_total: int = 0
    nodes_on_version: int = 0


class RolloutStepOut(BaseModel):
    id: int
    wave: int
    node_hostname: str
    system_code: str
    status: str
    from_version: str
    detail: str
    started_at: datetime | None
    finished_at: datetime | None


class RolloutOut(BaseModel):
    id: int
    release: ReleaseOut
    status: str
    current_wave: int
    message: str
    started_by: str
    approved_by: str | None
    created_at: datetime
    finished_at: datetime | None
    steps: list[RolloutStepOut]


class RolloutCreate(BaseModel):
    release_id: int


# ---------------------------------------------------------------- backups


class BackupOut(ORM):
    id: int
    created_at: datetime
    status: str
    size_bytes: int
    sha256: str
    verified: bool | None
    file_count: int = 0


class RestoreTestOut(BaseModel):
    id: int
    job_name: str
    backup_id: int
    started_at: datetime
    duration_ms: float
    passed: bool
    checks: list[dict[str, Any]]


class BackupJobOut(ORM):
    id: int
    name: str
    kind: str
    description: str
    interval_hours: int
    keep_daily: int
    keep_weekly: int
    last_run_at: datetime | None
    kept: int = 0
    pruned: int = 0
    last_backup: BackupOut | None = None
    last_restore_test: RestoreTestOut | None = None


# ---------------------------------------------------------------- public status page


class StatusDay(BaseModel):
    date: date
    down_minutes: float


class StatusSystem(BaseModel):
    code: str
    name: str
    model: str
    status: Literal["operational", "degraded", "maintenance", "outage"]
    uptime_24h: float
    uptime_7d: float
    uptime_30d: float
    mttr_minutes_30d: float | None
    incidents_30d: int
    days: list[StatusDay]


class StatusOut(BaseModel):
    overall: str
    generated_at: datetime
    systems: list[StatusSystem]
    incidents: list[IncidentOut]
