"""When a job runs next: an interval or a cron expression (UTC), optionally confined to a
daily backup window."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from croniter import croniter

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def valid_cron(expr: str) -> bool:
    return len(expr.split()) == 5 and croniter.is_valid(expr)


def valid_hhmm(value: str) -> bool:
    return bool(_HHMM.match(value))


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def in_window(at: datetime, start: str | None, end: str | None) -> bool:
    if not start or not end:
        return True
    now = at.hour * 60 + at.minute
    s, e = _minutes(start), _minutes(end)
    return s <= now < e if s <= e else (now >= s or now < e)


def next_window_open(at: datetime, start: str) -> datetime:
    s = _minutes(start)
    candidate = at.replace(hour=s // 60, minute=s % 60, second=0, microsecond=0)
    return candidate if candidate > at else candidate + timedelta(days=1)


def next_run(
    kind: str,
    every_s: int | None,
    cron: str | None,
    after: datetime,
    window_start: str | None = None,
    window_end: str | None = None,
) -> datetime | None:
    """The next scheduled time after ``after``; None for a manual job."""
    after = after.astimezone(UTC)
    if kind == "interval" and every_s:
        at = after + timedelta(seconds=every_s)
    elif kind == "cron" and cron:
        at = croniter(cron, after).get_next(datetime)
    else:
        return None
    if window_start and window_end and not in_window(at, window_start, window_end):
        at = next_window_open(at, window_start)
    return at
