"""Staged updates: canary first, approval gate, one system per wave, automatic rollback."""

from app import rollouts


def release_id(client, headers, component, version):
    return next(
        r["id"]
        for r in client.get("/api/releases", headers=headers).json()
        if r["component"] == component and r["version"] == version
    )


def versions(client, headers, kind):
    fleet = client.get("/api/fleet", headers=headers).json()
    return {n["hostname"]: n["version"] for s in fleet["systems"] for n in s["nodes"] if n["kind"] == kind}


def current(client, headers):
    return client.get("/api/rollouts?limit=1", headers=headers).json()[0]


def test_good_release_canary_then_approval_then_waves(client, operator, admin, advance):
    rid = release_id(client, operator, "control_pc", "2026.12.0")
    response = client.post("/api/rollouts", json={"release_id": rid}, headers=operator)
    assert response.status_code == 201
    rollout = response.json()
    assert [(s["wave"], s["node_hostname"]) for s in rollout["steps"]] == [
        (0, "qc-lab-01-cpc"),
        (1, "qc-inn-01-cpc"),
        (2, "qc-inn-02-cpc"),
        (3, "qc-inn-03-cpc"),
    ]

    advance(1)
    fleet = client.get("/api/fleet", headers=operator).json()
    assert {s["code"]: s["status"] for s in fleet["systems"]}["qc-lab-01"] == "maintenance"

    advance(rollouts.UPDATE_TICKS + rollouts.VERIFY_TICKS + 1)
    rollout = current(client, operator)
    assert rollout["status"] == "awaiting_approval"
    assert versions(client, operator, "control_pc")["qc-lab-01-cpc"] == "2026.12.0"
    assert versions(client, operator, "control_pc")["qc-inn-01-cpc"] == "2026.11.2"  # production waits

    advance(10)
    assert current(client, operator)["status"] == "awaiting_approval"  # semi-automatic: nothing happens alone

    response = client.post(f"/api/rollouts/{rollout['id']}/approve", headers=admin)
    assert response.status_code == 200 and response.json()["approved_by"] == "Lena Huber"
    advance(3 * (rollouts.UPDATE_TICKS + rollouts.VERIFY_TICKS + 1) + 3)
    rollout = current(client, operator)
    assert rollout["status"] == "completed"
    assert set(versions(client, operator, "control_pc").values()) == {"2026.12.0"}
    release = next(r for r in client.get("/api/releases", headers=operator).json() if r["id"] == rid)
    assert release["nodes_on_version"] == release["nodes_total"] == 4


def test_bad_release_fails_on_canary_and_rolls_back(client, operator, advance, run_db):
    rid = release_id(client, operator, "fpga_controller", "8.1.0-rc1")
    client.post("/api/rollouts", json={"release_id": rid}, headers=operator)
    advance(rollouts.UPDATE_TICKS + rollouts.VERIFY_TICKS + 2)

    rollout = current(client, operator)
    assert rollout["status"] == "rolled_back"
    canary, *rest = rollout["steps"]
    assert canary["status"] == "rolled_back" and "core device does not answer RPC" in canary["detail"]
    assert all(s["status"] == "skipped" for s in rest)
    assert set(versions(client, operator, "fpga_controller").values()) == {"8.0.4"}  # nothing changed

    from app import notify

    run_db(notify.deliver_queued)
    titles = [n["title"] for n in client.get("/api/notifications", headers=operator).json()]
    assert "Rollout of fpga_controller 8.1.0-rc1 rolled back" in titles


def test_only_one_rollout_at_a_time_and_nothing_to_do(client, operator):
    good = release_id(client, operator, "switch", "4.2.1")
    assert client.post("/api/rollouts", json={"release_id": good}, headers=operator).status_code == 201
    other = release_id(client, operator, "control_pc", "2026.12.0")
    assert client.post("/api/rollouts", json={"release_id": other}, headers=operator).status_code == 409

    stable = release_id(client, operator, "control_pc", "2026.11.2")
    rollout_id = current(client, operator)["id"]
    client.post(f"/api/rollouts/{rollout_id}/abort", headers=operator)
    response = client.post("/api/rollouts", json={"release_id": stable}, headers=operator)
    assert response.status_code == 409 and "already runs" in response.json()["detail"]
    assert client.post("/api/rollouts", json={"release_id": 9999}, headers=operator).status_code == 404


def test_abort_puts_updated_nodes_back(client, operator, advance):
    rid = release_id(client, operator, "switch", "4.2.1")
    rollout = client.post("/api/rollouts", json={"release_id": rid}, headers=operator).json()
    advance(rollouts.UPDATE_TICKS + 1)
    assert versions(client, operator, "switch")["qc-lab-01-sw"] == "4.2.1"

    response = client.post(f"/api/rollouts/{rollout['id']}/abort", headers=operator)
    assert response.status_code == 200 and response.json()["status"] == "aborted"
    assert set(versions(client, operator, "switch").values()) == {"4.2.0"}
    assert client.post(f"/api/rollouts/{rollout['id']}/abort", headers=operator).status_code == 409
    assert client.post(f"/api/rollouts/{rollout['id']}/approve", headers=operator).status_code == 409
    assert client.post("/api/rollouts/9999/approve", headers=operator).status_code == 404


def test_viewer_cannot_start_rollouts_and_history_is_seeded(client, viewer):
    rid = release_id(client, viewer, "switch", "4.2.1")
    assert client.post("/api/rollouts", json={"release_id": rid}, headers=viewer).status_code == 403
    history = client.get("/api/rollouts", headers=viewer).json()
    assert [r["status"] for r in history] == ["rolled_back", "completed"]
