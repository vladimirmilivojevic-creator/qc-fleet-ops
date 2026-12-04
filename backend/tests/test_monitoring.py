"""The simulated outage end to end: health checks -> alert engine -> incident -> notifications -> status page."""

import asyncio

import pytest
from sqlalchemy import select

from app import clock
from app.models import Event, SimState
from tests.conftest import IS_SQLITE


def active_alerts(client, headers):
    return {(a["rule_name"], a["node_hostname"]): a for a in client.get("/api/alerts", headers=headers).json()}


def test_fleet_overview(client, viewer, advance):
    advance(3)
    body = client.get("/api/fleet", headers=viewer).json()
    assert [s["code"] for s in body["systems"]] == ["qc-inn-01", "qc-inn-02", "qc-inn-03", "qc-lab-01"]
    assert all(s["status"] == "operational" for s in body["systems"])
    node = body["systems"][0]["nodes"][0]
    assert node["hostname"] == "qc-inn-01-sw" and node["rack_unit"] == 42  # top of the rack first
    assert node["last_values"]["up"] == 1.0
    assert "SNMP" in node["health_check"]
    assert body["outage_running"] is False and body["firing_alerts"] == 0


def test_outage_fires_alert_after_three_checks_and_opens_incident(client, operator, advance):
    assert client.post("/api/simulation/outage", headers=operator).status_code == 201

    advance(3)  # the fault starts at tick +1, so only two bad checks so far
    alert = active_alerts(client, operator)[("FPGA reference clock unlocked", "qc-inn-02-fpga")]
    assert alert["state"] == "pending" and alert["severity"] == "critical"

    advance(1)  # third bad check in a row
    alert = active_alerts(client, operator)[("FPGA reference clock unlocked", "qc-inn-02-fpga")]
    assert alert["state"] == "firing" and alert["last_value"] == 0

    fleet = client.get("/api/fleet", headers=operator).json()
    assert {s["code"]: s["status"] for s in fleet["systems"]}["qc-inn-02"] == "outage"
    assert fleet["open_incidents"] == 1 and fleet["outage_running"] is True

    status = client.get("/api/status").json()
    assert status["overall"] == "Partial outage"
    assert status["incidents"][0]["resolved_at"] is None


def test_outage_recovers_and_mttr_is_recorded(client, operator, advance):
    client.post("/api/simulation/outage", headers=operator)
    advance(40)  # the clock fault lasts 24 ticks, then 3 good checks clear it

    alerts = active_alerts(client, operator)
    assert ("FPGA reference clock unlocked", "qc-inn-02-fpga") not in alerts
    detail = client.get("/api/systems/qc-inn-02", headers=operator).json()
    latest = detail["incidents"][0]
    assert latest["title"] == "FPGA reference clock unlocked on qc-inn-02-fpga"
    assert latest["resolved_at"] is not None
    assert 1.5 < latest["duration_minutes"] < 3  # 24 bad ticks of 5 s, detected after 3, cleared after 3
    assert detail["uptime_24h"] < 100 and detail["mttr_minutes_30d"] is not None


def test_warning_alert_does_not_open_an_incident(client, operator, advance):
    client.post("/api/simulation/outage", headers=operator)
    advance(8)
    alert = active_alerts(client, operator)[("Rack inlet temperature high", "qc-inn-02-pdu")]
    assert alert["state"] == "firing" and alert["severity"] == "warning"
    assert client.get("/api/fleet", headers=operator).json()["open_incidents"] == 1  # only the critical FPGA one


def test_flapping_uplink_is_detected_and_muted(client, operator, advance):
    client.post("/api/simulation/outage", headers=operator)
    advance(14)
    alert = active_alerts(client, operator)[("Switch port errors", "qc-inn-03-sw")]
    assert alert["flapping"] is True

    titles = [n["title"] for n in client.get("/api/notifications?limit=100", headers=operator).json()]
    switch = [t for t in titles if "qc-inn-03-sw" in t]
    assert any(t.startswith("FLAPPING") for t in switch)
    # firing, resolved, firing, then one "flapping" message (x2 channels) and silence
    assert len(switch) == 8


def test_notifications_go_to_slack_and_discord_in_dry_run(client, operator, advance, run_db):
    client.post("/api/simulation/outage", headers=operator)
    advance(4)
    from app import notify

    run_db(notify.deliver_queued)
    rows = client.get("/api/notifications", headers=operator).json()
    firing = [n for n in rows if n["title"] == "FIRING: FPGA reference clock unlocked on qc-inn-02-fpga"]
    assert {n["channel"] for n in firing} == {"slack", "discord"}
    assert all(n["status"] == "dry_run" for n in firing)
    slack = next(n for n in firing if n["channel"] == "slack")
    assert slack["payload"]["blocks"][0]["type"] == "header"


def test_second_outage_while_running_is_rejected(client, operator):
    assert client.post("/api/simulation/outage", headers=operator).status_code == 201
    assert client.post("/api/simulation/outage", headers=operator).status_code == 409


def test_acknowledge_firing_alert(client, operator, viewer, advance):
    client.post("/api/simulation/outage", headers=operator)
    advance(4)
    alert = active_alerts(client, operator)[("FPGA reference clock unlocked", "qc-inn-02-fpga")]
    assert client.post(f"/api/alerts/{alert['id']}/ack", headers=viewer).status_code == 403
    response = client.post(f"/api/alerts/{alert['id']}/ack", headers=operator)
    assert response.status_code == 200 and response.json()["acknowledged_by"] == "Markus Steiner"
    pending = active_alerts(client, operator)[("Rack inlet temperature high", "qc-inn-02-pdu")]
    assert client.post(f"/api/alerts/{pending['id']}/ack", headers=operator).status_code == 409


def test_admin_changes_rule_and_disabling_clears_its_alerts(client, admin, operator, advance):
    client.post("/api/simulation/outage", headers=operator)
    advance(8)
    rules = {r["name"]: r for r in client.get("/api/alert-rules", headers=admin).json()}
    rule = rules["Rack inlet temperature high"]
    assert client.patch(f"/api/alert-rules/{rule['id']}", json={"threshold": 30}, headers=operator).status_code == 403

    response = client.patch(f"/api/alert-rules/{rule['id']}", json={"enabled": False}, headers=admin)
    assert response.status_code == 200 and response.json()["enabled"] is False
    assert ("Rack inlet temperature high", "qc-inn-02-pdu") not in active_alerts(client, admin)
    assert client.patch("/api/alert-rules/9999", json={"threshold": 1}, headers=admin).status_code == 404


def test_down_node_raises_unreachable_alert(client, operator, advance, run_db):
    from app.models import Fault, Node

    async def break_node(db):
        node = await db.scalar(select(Node).where(Node.hostname == "qc-inn-01-cpc"))
        state = await clock.get_state(db)
        db.add(
            Fault(
                node_id=node.id,
                kind="unreachable",
                start_tick=state.tick + 1,
                end_tick=state.tick + 10,
                label="power supply failed",
            )
        )
        await db.commit()

    run_db(break_node)
    advance(4)
    alerts = active_alerts(client, operator)
    assert alerts[("Node unreachable", "qc-inn-01-cpc")]["state"] == "firing"
    node = next(
        n
        for s in client.get("/api/fleet", headers=operator).json()["systems"]
        for n in s["nodes"]
        if n["hostname"] == "qc-inn-01-cpc"
    )
    assert node["status"] == "down" and node["last_values"] == {"up": 0.0}


def test_metrics_history_and_events(client, viewer, advance):
    advance(10)
    fleet = client.get("/api/fleet", headers=viewer).json()
    node_id = fleet["systems"][0]["nodes"][1]["id"]
    samples = client.get(f"/api/nodes/{node_id}/metrics?minutes=5", headers=viewer).json()
    assert len(samples) >= 10 and "cpu_pct" in samples[-1]["values"]
    events = client.get("/api/events", headers=viewer).json()
    assert events and events[0]["ts"] >= events[-1]["ts"]


def test_long_idle_period_is_skipped(client, run_db, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "sim_max_catchup_ticks", 5)

    async def jump(db):
        state = await clock.get_state(db)
        return await clock.advance_fleet(db, state.clock + 100 * clock.tick_length())

    assert run_db(jump) == 5

    async def last_event(db):
        return await db.scalar(select(Event).order_by(Event.id.desc()).limit(1))

    assert "quiet minutes skipped" in run_db(last_event).message


def test_requests_advance_the_clock_when_enabled(client, viewer, run_db, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "sim_auto_advance", True)
    monkeypatch.setattr(settings, "sim_max_catchup_ticks", 3)
    before = run_db(clock.get_state).tick
    client.get("/api/fleet", headers=viewer)
    assert run_db(clock.get_state).tick > before


@pytest.mark.skipif(IS_SQLITE, reason="needs two real database connections working in parallel")
def test_parallel_requests_never_simulate_the_same_tick_twice(client, run_db):
    from app.db import SessionLocal
    from app.models import MetricSample

    async def both():
        async def one():
            async with SessionLocal() as db:
                state = await db.scalar(select(SimState))
                return await clock.advance_fleet(db, state.clock + 10 * clock.tick_length())

        return await asyncio.gather(one(), one())

    results = asyncio.run(both())
    assert sorted(results) == [0, 10]  # one request simulated, the other saw the ticks were taken

    async def duplicates(db):
        rows = (await db.execute(select(MetricSample.node_id, MetricSample.ts))).all()
        return len(rows) - len(set(rows))

    assert run_db(duplicates) == 0
