"""Monitoring tick: health check every node, store metrics, run the alert engine, open/close incidents."""

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app import activity, domain, simulator
from app.models import Alert, AlertRule, Fault, Incident, MetricSample, Node, QcSystem


@dataclass
class Fleet:
    """Everything one tick needs, loaded once per request and kept in memory across ticks."""

    systems: list[QcSystem]
    nodes: list[Node]
    rules: list[AlertRule]
    alerts: dict[tuple[int, int], Alert]  # (rule_id, node_id) -> alert
    open_incidents: dict[int, Incident]  # system_id -> open incident
    faults: list[Fault] = field(default_factory=list)

    def rules_for(self, node: Node) -> list[AlertRule]:
        return [r for r in self.rules if r.enabled and r.node_kind in (None, node.kind)]


def run_checks(db: AsyncSession, fleet: Fleet, tick: int, ts: datetime) -> None:
    for node in fleet.nodes:
        if node.status == "maintenance":
            continue  # the update engine owns this node right now; its alerts are silenced
        reading = simulator.read_node(node, tick, fleet.faults)
        values = {"up": 1.0 if reading.up else 0.0, **reading.values}
        node.status = "up" if reading.up else "down"
        node.last_check_at, node.latency_ms, node.last_values = ts, reading.latency_ms, values
        db.add(MetricSample(node_id=node.id, ts=ts, values=values))

        for rule in fleet.rules_for(node):
            if not reading.up and rule.metric != "up":
                continue  # no data from a down node: leave its other alerts as they are
            evaluate_rule(db, fleet, rule, node, values.get(rule.metric), tick, ts)

    update_incidents(db, fleet, ts)


def evaluate_rule(
    db: AsyncSession, fleet: Fleet, rule: AlertRule, node: Node, value: float | None, tick: int, ts: datetime
) -> None:
    breached = domain.is_breached(rule.operator, rule.threshold, value)
    alert = fleet.alerts.get((rule.id, node.id))
    if alert is None:
        if not breached:
            return  # alert rows are created on the first bad reading
        alert = Alert(
            rule=rule, node=node, state="ok", flapping=False, consecutive_bad=0, consecutive_good=0, changes=[]
        )
        db.add(alert)
        fleet.alerts[(rule.id, node.id)] = alert

    before = domain.AlertState(
        alert.state, alert.flapping, alert.consecutive_bad, alert.consecutive_good, list(alert.changes)
    )
    after, notify = domain.evaluate_alert(before, breached, tick, rule.for_checks, rule.clear_checks)

    alert.state, alert.flapping, alert.changes = after.state, after.flapping, after.changes
    alert.consecutive_bad, alert.consecutive_good = after.bad, after.good
    alert.last_value, alert.updated_at = value, ts
    if after.state == "firing" and before.state != "firing":
        alert.started_at, alert.acknowledged_by, alert.acknowledged_at = ts, None, None
    if notify:
        announce(db, alert, notify, ts)


TITLES = {
    "firing": "FIRING",
    "resolved": "RESOLVED",
    "flapping": "FLAPPING (notifications paused)",
    "stable": "STABLE again",
}


def announce(db: AsyncSession, alert: Alert, what: str, ts: datetime) -> None:
    rule, node = alert.rule, alert.node
    severity = rule.severity if what == "firing" or (what == "stable" and alert.state == "firing") else "ok"
    if what == "flapping":
        severity = "warning"
    title = f"{TITLES[what]}: {rule.name} on {node.hostname}"
    text = (
        f"*{node.system.code}* · `{node.hostname}` ({node.kind.replace('_', ' ')})\n"
        f"{rule.metric} = {alert.last_value} · rule: {rule.operator} {rule.threshold:g} "
        f"for {rule.for_checks} checks · state now: {alert.state}"
    )
    activity.record(
        db, ts, "alert", title, severity=severity, system_code=node.system.code, notify_text=text, notify_event=what
    )


def update_incidents(db: AsyncSession, fleet: Fleet, ts: datetime) -> None:
    """A system is down while at least one critical alert on one of its nodes is firing."""
    critical: dict[int, list[Alert]] = {}
    for alert in fleet.alerts.values():
        if alert.state == "firing" and alert.rule.severity == "critical":
            critical.setdefault(alert.node.system_id, []).append(alert)

    for system in fleet.systems:
        firing = critical.get(system.id, [])
        incident = fleet.open_incidents.get(system.id)
        if firing and incident is None:
            first = min(firing, key=lambda a: a.started_at or ts)
            incident = Incident(
                system_id=system.id,
                title=f"{first.rule.name} on {first.node.hostname}",
                started_at=first.started_at or ts,
            )
            db.add(incident)
            fleet.open_incidents[system.id] = incident
            activity.record(
                db,
                ts,
                "incident",
                f"Incident opened on {system.code}: {incident.title}",
                severity="critical",
                system_code=system.code,
            )
        elif not firing and incident is not None:
            incident.resolved_at = ts
            minutes = (ts - incident.started_at).total_seconds() / 60
            activity.record(
                db,
                ts,
                "incident",
                f"Incident on {system.code} resolved after {minutes:.1f} min",
                severity="ok",
                system_code=system.code,
                notify_text=f"*{system.code}* is operational again. Time to recovery: {minutes:.1f} min.",
                notify_event="incident",
            )
            del fleet.open_incidents[system.id]
