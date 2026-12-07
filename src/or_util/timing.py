"""Small time helpers shared by the checks and the metrics."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from or_util.model import Case, Policy


def minutes(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 60


def at(day: date, mins: float) -> datetime:
    """The clock time `mins` minutes after midnight on `day`."""
    return datetime.combine(day, datetime.min.time()) + timedelta(minutes=mins)


def interval(c: Case) -> tuple[datetime, datetime] | None:
    """In-room to out-of-room, when both exist and the case ran forward in time."""
    if c.in_room is None or c.out_room is None or c.out_room <= c.in_room:
        return None
    return c.in_room, c.out_room


def actual_minutes(c: Case, basis: str = "room") -> float | None:
    """Actual duration: in-room to out-of-room, or incision to close (basis="procedure")."""
    a, b = (c.in_room, c.out_room) if basis == "room" else (c.incision, c.close)
    if a is None or b is None or b <= a:
        return None
    return minutes(a, b)


def booked_minutes(c: Case) -> float | None:
    """Booked duration: the booked_minutes column, else the scheduled slot length."""
    if c.booked is not None:
        return c.booked
    if c.sched_start is not None and c.sched_end is not None and c.sched_end > c.sched_start:
        return minutes(c.sched_start, c.sched_end)
    return None


def staffed_day(day: date, pol: Policy) -> bool:
    return day.weekday() in pol.staffed_days


def overlap(a: tuple[datetime, datetime], b: tuple[datetime, datetime]) -> float:
    """Minutes the two intervals share (0 when they do not touch)."""
    return max(0.0, minutes(max(a[0], b[0]), min(a[1], b[1])))


def covered(ivs: list[tuple[datetime, datetime]], lo: datetime, hi: datetime) -> float:
    """Minutes of [lo, hi] covered by at least one interval. Overlapping cases (OR002) count
    once, so a room is never more than 100% in use."""
    total, end = 0.0, lo
    for a, b in sorted(ivs):
        a, b = max(a, end), min(b, hi)
        if b > a:
            total += minutes(a, b)
            end = b
    return total
