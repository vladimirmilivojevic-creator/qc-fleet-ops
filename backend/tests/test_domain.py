"""Unit tests of the pure operations rules (no database)."""

from datetime import UTC, datetime, timedelta

import pytest

from app import domain
from app.config import normalize_database_url
from app.domain import AlertState, evaluate_alert


def run_checks(pattern: str, for_checks: int = 3, clear_checks: int = 3) -> list[tuple[str, bool, str | None]]:
    """Feed a pattern like 'xxx...' (x = breached) through the alert engine."""
    state, out = AlertState(), []
    for check_no, symbol in enumerate(pattern, start=1):
        state, notify = evaluate_alert(state, symbol == "x", check_no, for_checks, clear_checks)
        out.append((state.state, state.flapping, notify))
    return out


def test_alert_fires_only_after_n_bad_checks_in_a_row():
    result = run_checks("xx.xxx")
    assert [s for s, _, _ in result] == ["pending", "pending", "ok", "pending", "pending", "firing"]
    assert [n for _, _, n in result] == [None, None, None, None, None, "firing"]


def test_alert_clears_only_after_n_good_checks_in_a_row():
    result = run_checks("xxx..x...")
    states = [s for s, _, _ in result]
    assert states[2:] == ["firing", "firing", "firing", "firing", "firing", "firing", "ok"]
    assert result[-1][2] == "resolved"


def test_flapping_alert_sends_one_message_then_goes_quiet():
    # fire/resolve every 3 checks: changes at checks 3, 6, 9, 12 -> flapping on the 4th change
    result = run_checks("xxx..." * 4)
    notifications = [n for _, _, n in result if n]
    assert notifications == ["firing", "resolved", "firing", "flapping"]
    assert result[-1][1] is True


def test_flapping_ends_with_a_stable_message_when_changes_age_out():
    state, notify = AlertState(), None
    for check_no in range(1, 25):
        state, notify = evaluate_alert(state, (check_no - 1) % 6 < 3, check_no, 3, 3)
    assert state.flapping
    messages = []
    for check_no in range(25, 25 + domain.FLAP_WINDOW_CHECKS + 1):
        state, notify = evaluate_alert(state, False, check_no, 3, 3)
        if notify:
            messages.append(notify)
    assert messages == ["stable"]
    assert state.state == "ok" and not state.flapping


@pytest.mark.parametrize(
    ("operator", "threshold", "value", "expected"),
    [(">", 23.5, 24.0, True), (">", 23.5, 23.5, False), ("<", 1, 0, True), ("<", 1, 1, False), (">", 1, None, False)],
)
def test_is_breached(operator, threshold, value, expected):
    assert domain.is_breached(operator, threshold, value) is expected


def test_system_status_priority():
    assert domain.system_status(["warning", "critical"], in_maintenance=True) == "outage"
    assert domain.system_status([], in_maintenance=True) == "maintenance"
    assert domain.system_status(["warning"], in_maintenance=False) == "degraded"
    assert domain.system_status([], in_maintenance=False) == "operational"


NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def test_uptime_counts_incident_overlap_with_the_window():
    incidents = [
        (NOW - timedelta(hours=30), NOW - timedelta(hours=23)),  # 1 h inside the last 24 h
        (NOW - timedelta(minutes=30), None),  # still open: 30 min
    ]
    window = (NOW - timedelta(hours=24), NOW)
    assert domain.downtime_seconds(incidents, *window) == pytest.approx(90 * 60)
    assert domain.uptime_pct(incidents, *window) == pytest.approx(100 * (1 - 90 / 1440), abs=0.001)


def test_mttr_uses_resolved_incidents_only():
    incidents = [(NOW, NOW + timedelta(minutes=10)), (NOW, NOW + timedelta(minutes=30)), (NOW, None)]
    assert domain.mttr_minutes(incidents) == 20.0
    assert domain.mttr_minutes([(NOW, None)]) is None


def test_daily_downtime_splits_an_incident_over_midnight():
    incidents = [(datetime(2026, 12, 3, 23, 30, tzinfo=UTC), datetime(2026, 12, 4, 0, 15, tzinfo=UTC))]
    days = dict(domain.daily_downtime(incidents, 3, NOW))
    assert len(days) == 3
    assert days[datetime(2026, 12, 3).date()] == 30.0
    assert days[datetime(2026, 12, 4).date()] == 15.0


def test_retention_keeps_daily_and_weekly_like_restic():
    # one backup every 12 hours for 40 days
    backups = [(i, NOW - timedelta(hours=12 * i)) for i in range(80)]
    keep = domain.retention_keep(backups, keep_daily=7, keep_weekly=4)
    kept_days = {NOW.date() - (NOW - timedelta(hours=12 * i)).date() for i in keep}
    assert 0 in keep  # the newest backup is always kept
    assert len({d for d in kept_days if d.days < 7}) == 7
    assert 7 < len(keep) <= 11  # 7 daily + up to 4 weekly (some weekly ones are also daily ones)
    assert max(kept_days).days > 14  # weekly backups reach back further than the daily ones


def test_retention_with_few_backups_keeps_all():
    backups = [(1, NOW), (2, NOW - timedelta(days=1))]
    assert domain.retention_keep(backups, 7, 4) == {1, 2}


def test_plan_waves_canary_on_lab_then_one_system_per_wave():
    nodes = [(11, "qc-inn-02", "production"), (10, "qc-inn-01", "production"), (12, "qc-lab-01", "lab")]
    assert domain.plan_waves(nodes) == [[12], [10], [11]]
    assert domain.plan_waves([]) == []


def test_plan_waves_without_lab_uses_first_production_node_as_canary():
    nodes = [(2, "qc-inn-02", "production"), (1, "qc-inn-01", "production"), (3, "qc-inn-01", "production")]
    assert domain.plan_waves(nodes) == [[1], [3], [2]]


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("postgres://u:p@h/db", "postgresql+asyncpg://u:p@h/db"),
        (
            "postgresql://u:p@h/db?sslmode=require&channel_binding=require",
            "postgresql+asyncpg://u:p@h/db?ssl=require",
        ),
        ("sqlite+aiosqlite:///./x.db", "sqlite+aiosqlite:///./x.db"),
    ],
)
def test_normalize_database_url(url, expected):
    assert normalize_database_url(url) == expected


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(45, "45 s"), (600, "10 min"), (12_600, "3.5 h"), (3 * 86400, "3 days")],
)
def test_format_gap(seconds, text):
    assert domain.format_gap(seconds) == text
