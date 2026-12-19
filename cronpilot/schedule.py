"""Schedule parsing and next-run computation for CronPilot.

Supported schedule expressions
------------------------------
- ``@every 30s`` / ``@every 15m`` / ``@every 2h`` / ``@every 1d`` — fixed interval
- ``@hourly``, ``@daily``, ``@midnight``, ``@weekly``, ``@monthly``, ``@yearly``
- ``@daily HH:MM`` — a specific local time every day
- Standard 5-field cron: ``minute hour day-of-month month day-of-week``
  with ``*``, ``*/step``, ``a-b``, ``a-b/step``, ``a,b,c`` and single-value
  ``a/step`` (from ``a`` to the end of the range) syntax, plus JAN-DEC and
  SUN-SAT names. As in Vixie cron, when both day-of-month and day-of-week
  are restricted, a day matches if either matches.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set

INTERVAL_RE = re.compile(r"^@every\s+(\d+)\s*([smhd])$", re.IGNORECASE)
DAILY_RE = re.compile(r"^@daily\s+(\d{1,2}):(\d{2})$", re.IGNORECASE)
UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}

SPECIALS = {
    "@hourly": "0 * * * *",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@weekly": "0 0 * * 0",
    "@monthly": "0 0 1 * *",
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
}

MONTH_NAMES = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}
DOW_NAMES = {
    "SUN": 0, "MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6,
}

MAX_SEARCH_DAYS = 4 * 366  # enough for Feb 29 even around century years


class ScheduleError(ValueError):
    """Raised when a schedule expression cannot be parsed."""


def _to_int(token: str, names: Optional[Dict[str, int]], field: str) -> int:
    token = token.strip()
    if names and token.upper() in names:
        return names[token.upper()]
    if not token.isdigit():
        raise ScheduleError(f"invalid {field}: {token!r}")
    return int(token)


def _parse_field(
    expr: str, lo: int, hi: int, field: str, names: Optional[Dict[str, int]] = None
) -> List[int]:
    values: Set[int] = set()
    for part in expr.split(","):
        part = part.strip()
        if not part:
            raise ScheduleError(f"empty {field} item in {expr!r}")
        step = 1
        base = part
        has_step = "/" in part
        if has_step:
            base, step_text = part.split("/", 1)
            if not step_text.isdigit() or int(step_text) <= 0:
                raise ScheduleError(f"invalid step in {field}: {part!r}")
            step = int(step_text)
        if base == "*":
            start, end = lo, hi
        elif "-" in base:
            first, last = base.split("-", 1)
            start = _to_int(first, names, field)
            end = _to_int(last, names, field)
        else:
            start = _to_int(base, names, field)
            end = hi if has_step else start
        if start < lo or end > hi or start > end:
            raise ScheduleError(f"{field} out of range ({lo}-{hi}): {part!r}")
        values.update(range(start, end + 1, step))
    if not values:
        raise ScheduleError(f"no values for {field}")
    return sorted(values)


class CronSchedule:
    def __init__(
        self,
        expression: str,
        minutes: List[int],
        hours: List[int],
        doms: List[int],
        months: List[int],
        dows: List[int],
        dom_restricted: bool,
        dow_restricted: bool,
    ):
        self.expression = expression
        self.minutes = minutes
        self.hours = hours
        self.doms = doms
        self.months = months
        self.dows = dows
        self._dom_restricted = dom_restricted
        self._dow_restricted = dow_restricted

    def _day_matches(self, moment: datetime) -> bool:
        if moment.month not in self.months:
            return False
        dom_ok = moment.day in self.doms
        cron_dow = (moment.weekday() + 1) % 7  # Python Monday=0, cron Sunday=0
        dow_ok = cron_dow in self.dows
        if self._dom_restricted and self._dow_restricted:
            return dom_ok or dow_ok
        return dom_ok and dow_ok

    def matches(self, moment: datetime) -> bool:
        if moment.minute not in self.minutes:
            return False
        if moment.hour not in self.hours:
            return False
        return self._day_matches(moment)

    def next_run(self, after: datetime) -> datetime:
        candidate = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
        limit = candidate + timedelta(days=MAX_SEARCH_DAYS)
        while candidate <= limit:
            if not self._day_matches(candidate):
                candidate = (candidate + timedelta(days=1)).replace(hour=0, minute=0)
                continue
            if candidate.hour not in self.hours:
                candidate = candidate.replace(minute=0) + timedelta(hours=1)
                continue
            if candidate.minute not in self.minutes:
                candidate += timedelta(minutes=1)
                continue
            return candidate
        raise ScheduleError(f"no run time within 4 years for {self.expression!r}")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"CronSchedule({self.expression!r})"


class IntervalSchedule:
    def __init__(self, expression: str, seconds: int):
        self.expression = expression
        self.interval_seconds = seconds

    def next_run(self, after: datetime) -> datetime:
        return after + timedelta(seconds=self.interval_seconds)

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"IntervalSchedule({self.expression!r}, {self.interval_seconds}s)"


def _parse_cron(expression: str) -> CronSchedule:
    fields = expression.split()
    if len(fields) != 5:
        raise ScheduleError(
            f"cron expression needs 5 fields (minute hour day month weekday): {expression!r}"
        )
    minute_s, hour_s, dom_s, month_s, dow_s = fields
    minutes = _parse_field(minute_s, 0, 59, "minute")
    hours = _parse_field(hour_s, 0, 23, "hour")
    doms = _parse_field(dom_s, 1, 31, "day-of-month")
    months = _parse_field(month_s, 1, 12, "month", MONTH_NAMES)
    dows = _parse_field(dow_s, 0, 7, "day-of-week", DOW_NAMES)
    if 7 in dows:
        dows = sorted({0 if d == 7 else d for d in dows})
    return CronSchedule(
        expression,
        minutes,
        hours,
        doms,
        months,
        dows,
        dom_s.strip() != "*",
        dow_s.strip() != "*",
    )


def parse_schedule(expression: str):
    """Parse *expression* into an object with a ``next_run(after)`` method."""
    expr = " ".join((expression or "").split())
    if not expr:
        raise ScheduleError("schedule is empty")

    match = INTERVAL_RE.match(expr)
    if match:
        amount = int(match.group(1))
        unit = match.group(2).lower()
        if amount <= 0:
            raise ScheduleError("interval must be positive")
        seconds = amount * UNIT_SECONDS[unit]
        return IntervalSchedule(expr, seconds)

    match = DAILY_RE.match(expr)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ScheduleError("time must be HH:MM between 00:00 and 23:59")
        return _parse_cron(f"{minute} {hour} * * *")

    special = SPECIALS.get(expr.lower())
    if special:
        return _parse_cron(special)

    return _parse_cron(expr)


def upcoming(expression: str, start: datetime, count: int = 5) -> List[datetime]:
    """Return the next *count* run times for *expression* strictly after *start*."""
    schedule = parse_schedule(expression)
    times: List[datetime] = []
    cursor = start
    for _ in range(max(0, int(count))):
        cursor = schedule.next_run(cursor)
        times.append(cursor)
    return times
