"""Alerts, alert rules, incidents and the Slack/Discord notification log."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from app import activity, clock, notify, reports
from app.deps import DB, Admin, CurrentUser, Operator, advance_clock
from app.models import Alert, AlertRule, Incident, Node, Notification
from app.schemas import AlertOut, AlertRuleOut, AlertRuleUpdate, IncidentOut, NotificationOut

router = APIRouter(prefix="/api", tags=["alerts"], dependencies=[Depends(advance_clock)])


def alert_out(alert: Alert) -> AlertOut:
    rule, node = alert.rule, alert.node
    return AlertOut(
        id=alert.id,
        state=alert.state,
        flapping=alert.flapping,
        severity=rule.severity,
        rule_name=rule.name,
        metric=rule.metric,
        operator=rule.operator,
        threshold=rule.threshold,
        last_value=alert.last_value,
        node_hostname=node.hostname,
        system_code=node.system.code,
        started_at=alert.started_at,
        updated_at=alert.updated_at,
        acknowledged_by=alert.acknowledged_by,
    )


@router.get("/alerts")
async def active_alerts(db: DB, user: CurrentUser) -> list[AlertOut]:
    """Alerts that are pending, firing or flapping. Critical first, then the newest."""
    alerts = await db.scalars(
        select(Alert)
        .where((Alert.state != "ok") | Alert.flapping)
        .options(selectinload(Alert.rule), selectinload(Alert.node).selectinload(Node.system))
    )
    order = {"firing": 0, "pending": 1, "ok": 2}
    return sorted(
        (alert_out(a) for a in alerts),
        key=lambda a: (a.severity != "critical", order[a.state], -(a.updated_at.timestamp() if a.updated_at else 0)),
    )


@router.post("/alerts/{alert_id}/ack")
async def acknowledge(alert_id: int, db: DB, user: Operator) -> AlertOut:
    """Mark as "I am on it" so the team sees who handles it. The alert keeps firing until the problem is gone."""
    options = [selectinload(Alert.rule), selectinload(Alert.node).selectinload(Node.system)]
    alert = await db.get(Alert, alert_id, options=options)
    if alert is None or alert.state != "firing":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a firing alert can be acknowledged")
    now = (await clock.get_state(db)).clock
    alert.acknowledged_by, alert.acknowledged_at = user.full_name, now
    activity.record(
        db,
        now,
        "alert",
        f"{alert.rule.name} on {alert.node.hostname} acknowledged",
        system_code=alert.node.system.code,
        actor=user.full_name,
    )
    await db.commit()
    return alert_out(alert)


@router.get("/alert-rules")
async def alert_rules(db: DB, user: CurrentUser) -> list[AlertRuleOut]:
    rules = await db.scalars(select(AlertRule).order_by(AlertRule.severity, AlertRule.id))
    return [AlertRuleOut.model_validate(r) for r in rules]


@router.patch("/alert-rules/{rule_id}")
async def update_rule(rule_id: int, body: AlertRuleUpdate, db: DB, user: Admin) -> AlertRuleOut:
    rule = await db.get(AlertRule, rule_id)
    if rule is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rule not found")
    changes = body.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(rule, field, value)
    if changes.get("enabled") is False:  # a disabled rule must not leave alerts firing forever
        await db.execute(
            update(Alert)
            .where(Alert.rule_id == rule.id)
            .values(state="ok", flapping=False, consecutive_bad=0, consecutive_good=0, changes=[])
        )
    now = (await clock.get_state(db)).clock
    summary = ", ".join(f"{k}={v}" for k, v in changes.items())
    activity.record(db, now, "user", f"Alert rule '{rule.name}' changed: {summary}", actor=user.full_name)
    await db.commit()
    return AlertRuleOut.model_validate(rule)


@router.get("/incidents")
async def incidents(db: DB, user: CurrentUser, limit: int = Query(20, ge=1, le=100)) -> list[IncidentOut]:
    rows = await db.scalars(
        select(Incident).options(selectinload(Incident.system)).order_by(Incident.started_at.desc()).limit(limit)
    )
    return [reports.incident_out(i) for i in rows]


@router.get("/notifications")
async def notifications(db: DB, user: CurrentUser, limit: int = Query(30, ge=1, le=200)) -> list[NotificationOut]:
    rows = await db.scalars(
        select(Notification).order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit)
    )
    return [NotificationOut.model_validate(n) for n in rows]


@router.post("/notifications/test")
async def test_notification(db: DB, user: Admin) -> list[NotificationOut]:
    """Send a test message to the configured Slack and Discord webhooks (dry run if none is configured)."""
    notify.queue(
        db,
        event="test",
        severity="info",
        title="Test notification from QC Fleet Ops",
        text=f"Sent by {user.full_name}. If you can read this, alert delivery works.",
    )
    await db.commit()
    await notify.deliver_queued(db)
    rows = await db.scalars(
        select(Notification).where(Notification.event == "test").order_by(Notification.id.desc()).limit(2)
    )
    return [NotificationOut.model_validate(n) for n in rows]
