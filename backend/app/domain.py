"""Operations rules as plain functions: no database, no network. Each one is unit-tested directly.

- Alert engine: thresholds with "N bad checks in a row" before firing and flap detection.
- Uptime and MTTR from incidents.
- Backup retention ("keep 7 daily, 4 weekly", same meaning as restic's --keep-daily/--keep-weekly).
- Staged update plan: canary first, then one system per wave.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

# ---------------------------------------------------------------- alert engine

FLAP_WINDOW_CHECKS = 60  # look at the last 60 checks (5 minutes at one check every 5 s)
FLAP_THRESHOLD = 4  # 4 or more fire/resolve changes in that window = flapping


def is_breached(operator: str, threshold: float, value: float | None) -> bool:
    if value is None:
        return False
    return value > threshold if operator == ">" else value < threshold


@dataclass
class AlertState:
    state: str = "ok"  # ok | pending | firing
    flapping: bool = False
    bad: int = 0  # breached checks in a row
    good: int = 0  # healthy checks in a row
    changes: list[int] = field(default_factory=list)  # check numbers when it fired or resolved


def evaluate_alert(
    current: AlertState, breached: bool, check_no: int, for_checks: int, clear_checks: int
) -> tuple[AlertState, str | None]:
    """One check of one rule on one node. Returns the new state and what to notify about (or None).

    - Fires only after `for_checks` bad checks in a row and clears only after `clear_checks` good ones,
      so a single bad reading does not page anyone.
    - If it still fires and clears 4+ times within 60 checks, it is flapping: we send one
      "flapping" message, mute the rest, and send one "stable" message when it calms down.
    """
    bad = current.bad + 1 if breached else 0
    good = 0 if breached else current.good + 1

    state, changed = current.state, None
    if state in ("ok", "pending"):
        if bad >= for_checks:
            state, changed = "firing", "firing"
        else:
            state = "pending" if breached else "ok"
    elif state == "firing" and good >= clear_checks:
        state, changed = "ok", "resolved"

    changes = [c for c in current.changes if c > check_no - FLAP_WINDOW_CHECKS]
    if changed:
        changes.append(check_no)
    flapping = len(changes) >= FLAP_THRESHOLD

    notify = None
    if flapping and not current.flapping:
        notify = "flapping"
    elif current.flapping and not flapping:
        notify = "stable"
    elif changed and not flapping:
        notify = changed
    return AlertState(state, flapping, bad, good, changes), notify


def format_gap(seconds: int) -> str:
    """Human-readable length of a gap: 45 s, 12 min, 3.5 h, 2 days."""
    if seconds < 120:
        return f"{seconds} s"
    if seconds < 2 * 3600:
        return f"{seconds // 60} min"
    if seconds < 2 * 86400:
        return f"{seconds / 3600:.1f} h"
    return f"{seconds // 86400} days"


def system_status(firing_severities: list[str], in_maintenance: bool) -> str:
    """Status shown on the dashboard and the public status page."""
    if "critical" in firing_severities:
        return "outage"
    if in_maintenance:
        return "maintenance"
    if firing_severities:
        return "degraded"
    return "operational"


# ---------------------------------------------------------------- uptime and MTTR

Interval = tuple[datetime, datetime | None]  # (started_at, resolved_at or None while still open)


def downtime_seconds(incidents: list[Interval], window_start: datetime, window_end: datetime) -> float:
    """Seconds of the window covered by incidents (an open incident lasts until the window end)."""
    total = 0.0
    for started, resolved in incidents:
        start = max(started, window_start)
        end = min(resolved or window_end, window_end)
        total += max(0.0, (end - start).total_seconds())
    return total


def uptime_pct(incidents: list[Interval], window_start: datetime, window_end: datetime) -> float:
    window = (window_end - window_start).total_seconds()
    down = downtime_seconds(incidents, window_start, window_end)
    return round(100 * (1 - down / window), 3)


def mttr_minutes(incidents: list[Interval]) -> float | None:
    """Mean time to recovery: average duration of the resolved incidents."""
    durations = [(resolved - started).total_seconds() for started, resolved in incidents if resolved]
    if not durations:
        return None
    return round(sum(durations) / len(durations) / 60, 1)


def daily_downtime(incidents: list[Interval], days: int, now: datetime) -> list[tuple[date, float]]:
    """Downtime minutes per calendar day (UTC) for the last `days` days, oldest first."""
    result = []
    for offset in range(days - 1, -1, -1):
        day = (now - timedelta(days=offset)).date()
        start = datetime(day.year, day.month, day.day, tzinfo=now.tzinfo)
        end = min(start + timedelta(days=1), now)
        result.append((day, round(downtime_seconds(incidents, start, end) / 60, 1)))
    return result


# ---------------------------------------------------------------- backup retention


def retention_keep(backups: list[tuple[int, datetime]], keep_daily: int, keep_weekly: int) -> set[int]:
    """Which backups to keep, given (id, created_at) pairs.

    Newest first: keep the newest backup of each of the last `keep_daily` days that have backups,
    and the newest of each of the last `keep_weekly` ISO weeks. The newest backup is always kept.
    """
    keep: set[int] = set()
    days: set[date] = set()
    weeks: set[tuple[int, int]] = set()
    for backup_id, created in sorted(backups, key=lambda b: b[1], reverse=True):
        day, week = created.date(), created.isocalendar()[:2]
        if day not in days and len(days) < keep_daily:
            days.add(day)
            keep.add(backup_id)
        if week not in weeks and len(weeks) < keep_weekly:
            weeks.add(week)
            keep.add(backup_id)
    return keep


# ---------------------------------------------------------------- staged updates


def plan_waves(nodes: list[tuple[int, str, str]]) -> list[list[int]]:
    """Split (node_id, system_code, system_role) into update waves.

    Wave 0 is the canary: one node on the lab system. After that, one production system per wave,
    so at most one quantum computer is in maintenance at a time.
    """
    ordered = sorted(nodes, key=lambda n: (n[2] != "lab", n[1], n[0]))
    if not ordered:
        return []
    canary, rest = ordered[0], ordered[1:]
    waves: dict[str, list[int]] = {}
    for node_id, system_code, _role in rest:
        waves.setdefault(system_code, []).append(node_id)
    return [[canary[0]], *waves.values()]
