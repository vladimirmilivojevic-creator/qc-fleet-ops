"""Auth, roles, public endpoints, Ansible inventory, notifications delivery and demo reset."""

import httpx
import pytest

from app import notify
from app.config import settings
from tests.conftest import login


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_login_and_me(client, viewer):
    me = client.get("/api/auth/me", headers=viewer).json()
    assert me["role"] == "viewer" and me["full_name"] == "Sophie Wagner"


@pytest.mark.parametrize("password", ["wrong", ""])
def test_login_rejects_bad_password(client, password):
    response = client.post("/api/auth/login", data={"username": "admin@fleet.demo", "password": password})
    assert response.status_code in (401, 422)


def test_unknown_user_gets_the_same_message(client):
    response = client.post("/api/auth/login", data={"username": "nobody@fleet.demo", "password": "x"})
    assert response.status_code == 401 and response.json()["detail"] == "Incorrect email or password"


def test_protected_endpoints_need_a_token(client):
    assert client.get("/api/fleet").status_code == 401
    assert client.get("/api/fleet", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_roles(client, viewer, operator, admin):
    assert client.post("/api/simulation/outage", headers=viewer).status_code == 403
    assert client.post("/api/simulation/reset", headers=operator).status_code == 403
    assert client.post("/api/notifications/test", headers=operator).status_code == 403


def test_public_status_page(client):
    body = client.get("/api/status").json()
    assert body["overall"] == "All systems operational"
    system = next(s for s in body["systems"] if s["code"] == "qc-inn-01")
    assert len(system["days"]) == 30
    assert 99.0 < system["uptime_30d"] < 100 and system["incidents_30d"] == 2
    assert system["mttr_minutes_30d"] == 12.5  # seeded incidents of 18 and 7 minutes
    assert body["incidents"][0]["system_code"] == "qc-inn-03"  # the newest seeded incident


def test_system_detail(client, viewer):
    body = client.get("/api/systems/qc-lab-01", headers=viewer).json()
    assert body["role"] == "lab" and len(body["nodes"]) == 4
    assert client.get("/api/systems/qc-xx-99", headers=viewer).status_code == 404


def test_prometheus_metrics(client, advance):
    advance(1)
    text = client.get("/metrics").text
    assert "# TYPE qc_node_up gauge" in text
    assert 'qc_node_inlet_temp_c{system="qc-inn-02",node="qc-inn-02-pdu",kind="pdu"}' in text


def test_ansible_inventory(client, viewer):
    inventory = client.get("/api/inventory/ansible", headers=viewer).json()
    assert inventory["control_pcs"]["hosts"] == ["qc-inn-01-cpc", "qc-inn-02-cpc", "qc-inn-03-cpc", "qc-lab-01-cpc"]
    assert "qc-lab-01-fpga" in inventory["lab"]["hosts"]
    assert inventory["_meta"]["hostvars"]["qc-inn-02-sw"]["ansible_host"] == "10.20.3.2"
    assert "qc_inn_02" in inventory["all"]["children"]
    assert inventory["switches"]["hosts"][0] == "qc-inn-01-sw"


def test_incidents_list(client, viewer):
    rows = client.get("/api/incidents?limit=3", headers=viewer).json()
    assert len(rows) == 3 and rows[0]["duration_minutes"] == 9.0


def test_test_notification_dry_run(client, admin):
    rows = client.post("/api/notifications/test", headers=admin).json()
    assert {r["channel"] for r in rows} == {"slack", "discord"}
    assert {r["status"] for r in rows} == {"dry_run"}


def test_webhooks_are_posted_when_configured(client, admin, monkeypatch):
    received = []

    def handler(request: httpx.Request) -> httpx.Response:
        received.append(request.url.host)
        return httpx.Response(500 if request.url.host == "discord.example" else 200)

    monkeypatch.setattr(settings, "slack_webhook_url", "https://hooks.slack.example/T000/B000/XXX")
    monkeypatch.setattr(settings, "discord_webhook_url", "https://discord.example/api/webhooks/1/abc")
    monkeypatch.setattr(notify, "make_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    rows = {r["channel"]: r for r in client.post("/api/notifications/test", headers=admin).json()}
    assert rows["slack"]["status"] == "sent"
    assert rows["discord"]["status"] == "failed" and "500" in rows["discord"]["error"]
    assert sorted(received) == ["discord.example", "hooks.slack.example"]


def test_discord_payload_has_color_by_severity():
    payload = notify.discord_payload("FIRING: x", "text", "critical")
    assert payload["embeds"][0]["color"] == notify.COLORS["critical"]


def test_reset_demo(client, admin, operator):
    client.post("/api/simulation/outage", headers=operator)
    assert client.post("/api/simulation/reset", headers=admin).json() == {"status": "reset"}
    fresh = login(client, "admin@fleet.demo")
    assert client.get("/api/fleet", headers=fresh).json()["outage_running"] is False
