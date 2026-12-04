"""Backups, retention and restore tests."""

import io
import json
import tarfile

from app import backups


def jobs(client, headers):
    return {j["name"]: j for j in client.get("/api/backup-jobs", headers=headers).json()}


def test_seeded_history_follows_the_retention_policy(client, viewer):
    job = jobs(client, viewer)["Fleet Ops database"]
    assert (job["keep_daily"], job["keep_weekly"]) == (7, 4)
    assert 7 <= job["kept"] <= 11 and job["pruned"] > 50  # 35 days of backups every 12 hours
    catalog = client.get(f"/api/backup-jobs/{job['id']}/backups?limit=200", headers=viewer).json()
    assert catalog[0]["status"] == "ok" and catalog[0]["file_count"] == 4
    assert {b["status"] for b in catalog} == {"ok", "pruned"}


def test_seeded_restore_test_caught_the_corrupted_archive(client, viewer):
    tests = client.get("/api/restore-tests?limit=100", headers=viewer).json()
    failed = [t for t in tests if not t["passed"]]
    assert len(failed) == 1 and failed[0]["job_name"] == "Control PC configs"
    first_failed_check = next(c for c in failed[0]["checks"] if not c["ok"])
    assert first_failed_check["name"] == "Archive checksum matches the catalog"
    assert tests[0]["passed"]  # newer backups verify fine again


def test_manual_backup_and_restore_test(client, operator, viewer):
    job = jobs(client, operator)["Control PC configs"]
    assert client.post(f"/api/backup-jobs/{job['id']}/run", headers=viewer).status_code == 403

    response = client.post(f"/api/backup-jobs/{job['id']}/run", headers=operator)
    assert response.status_code == 201
    backup = response.json()
    assert backup["file_count"] == 12  # 3 files from each of the 4 control PCs
    assert backup["verified"] is None

    response = client.post(f"/api/backup-jobs/{job['id']}/restore-test", headers=operator)
    assert response.status_code == 201
    test = response.json()
    assert test["passed"] and test["backup_id"] == backup["id"]
    assert [c["name"] for c in test["checks"]] == [
        "Archive checksum matches the catalog",
        "Archive extracts",
        "Every file matches its manifest checksum",
    ]
    catalog = client.get(f"/api/backup-jobs/{job['id']}/backups?limit=1", headers=operator).json()
    assert catalog[0]["verified"] is True

    events = [e["message"] for e in client.get("/api/events", headers=operator).json()]
    assert any(m.startswith("Restore test passed for 'Control PC configs'") for m in events)


def test_database_snapshot_restore_checks_row_counts(client, operator):
    job = jobs(client, operator)["Fleet Ops database"]
    test = client.post(f"/api/backup-jobs/{job['id']}/restore-test", headers=operator).json()
    rows_check = test["checks"][-1]
    assert rows_check["name"] == "Database snapshot loads with the expected row counts"
    assert rows_check["ok"] and "nodes=16" in rows_check["detail"]


def test_unknown_job_is_404(client, operator):
    assert client.post("/api/backup-jobs/999/run", headers=operator).status_code == 404
    assert client.get("/api/backup-jobs/999/backups", headers=operator).status_code == 404


def test_verify_archive_detects_changed_and_broken_archives():
    archive, manifest = backups.build_archive({"a.txt": b"hello", "b/c.json": json.dumps([1, 2]).encode()})
    good = backups.verify_archive(archive, backups.sha256(archive), manifest)
    assert all(c["ok"] for c in good)

    # same archive, but one file inside was changed after the manifest was written
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in (("a.txt", b"HELLO"), ("b/c.json", b"[1, 2]")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    changed = buffer.getvalue()
    checks = backups.verify_archive(changed, backups.sha256(changed), manifest)
    assert [c["ok"] for c in checks] == [True, True, False]
    assert "a.txt" in checks[2]["detail"]

    broken = backups.verify_archive(b"not a tar file", "0" * 64, manifest)
    assert [c["ok"] for c in broken] == [False, False]
    assert backups.verify_archive(None, "0" * 64, manifest)[1]["ok"] is False


def test_row_count_check_fails_when_snapshot_is_incomplete():
    archive, manifest = backups.build_archive({"nodes.json": b"[{}, {}]"})
    manifest["rows"] = {"nodes": 3}
    checks = backups.verify_archive(archive, backups.sha256(archive), manifest)
    assert checks[-1]["ok"] is False and checks[-1]["detail"] == "nodes=2"


def test_scheduler_runs_due_jobs(client, operator, advance, run_db):
    from sqlalchemy import update

    from app.models import BackupJob

    async def make_due(db):
        await db.execute(update(BackupJob).values(last_run_at=None, last_restore_test_at=None))
        await db.commit()

    before = {name: j["kept"] + j["pruned"] for name, j in jobs(client, operator).items()}
    run_db(make_due)
    advance(1)
    after = jobs(client, operator)
    assert all(after[name]["kept"] + after[name]["pruned"] == count + 1 for name, count in before.items())
    assert all(j["last_restore_test"]["passed"] for j in after.values())
