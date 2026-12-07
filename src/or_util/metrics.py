"""Room utilization, first-case starts, turnover, overtime and same-day cancellations."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

from or_util.blocks import BlockDay
from or_util.model import Case, Policy
from or_util.stats import mean, median, percentile
from or_util.timing import at, covered, interval, minutes, staffed_day

NO_REASON = "(no reason given)"


@dataclass(frozen=True)
class Dist:
    key: str
    n: int
    mean: float | None
    median: float | None
    p90: float | None


def dist(key: str, values: list[float]) -> Dist:
    return Dist(key, len(values), mean(values), median(values), percentile(values, 90))


def by_room(cases: Iterable[Case]) -> dict[str, list[Case]]:
    out: dict[str, list[Case]] = defaultdict(list)
    for c in cases:
        out[c.room].append(c)
    return dict(sorted(out.items()))


@dataclass(frozen=True)
class RoomUtil:
    key: str
    room_days: int
    staffed_minutes: float
    used_minutes: float
    utilization: float | None
    cases: int


def room_utilization(cases: list[Case], bdays: list[BlockDay],
                     pol: Policy) -> tuple[RoomUtil, list[RoomUtil]]:
    """In-room minutes inside the staffed day over staffed minutes, per room-day that had a
    case or a block on a staffed day."""
    window = pol.staffed_end - pol.staffed_start
    ivs: dict[tuple[str, date], list[tuple[datetime, datetime]]] = defaultdict(list)
    for c in cases:
        iv = interval(c)
        if iv is None or c.day is None or c.cancelled or not staffed_day(c.day, pol):
            continue
        ivs[(c.room, c.day)].append(iv)
    count = {k: len(v) for k, v in ivs.items()}
    used = {k: covered(v, at(k[1], pol.staffed_start), at(k[1], pol.staffed_end))
            for k, v in ivs.items()}
    days = set(used)
    days |= {(b.room, b.day) for b in bdays if staffed_day(b.day, pol)}

    def build(key: str, keys: list[tuple[str, date]]) -> RoomUtil:
        u = sum(used.get(k, 0.0) for k in keys)
        tot = len(keys) * window
        return RoomUtil(key, len(keys), tot, u, u / tot if tot else None,
                        sum(count.get(k, 0) for k in keys))

    rooms = sorted({r for r, _ in days})
    return (build("All rooms", sorted(days)),
            [build(r, sorted(k for k in days if k[0] == r)) for r in rooms])


@dataclass(frozen=True)
class FirstCase:
    key: str
    n: int
    on_time: int
    rate: float | None
    mean_late: float | None  # mean minutes past the scheduled start, late cases only


def first_case_starts(cases: list[Case], pol: Policy) -> tuple[FirstCase, list[FirstCase]]:
    """First elective case by scheduled start in each staffed room-day; on time when in-room is
    no later than scheduled start plus the grace minutes. The first case is chosen before
    in-room times are looked at, so a first case with no in-room time drops its room-day
    instead of promoting the second case to first."""
    firsts: dict[tuple[str, date], Case] = {}
    for c in cases:
        if (c.day is None or c.cancelled or c.case_type != "elective" or c.sched_start is None
                or not staffed_day(c.day, pol)):
            continue
        cur = firsts.get((c.room, c.day))
        if cur is None or (c.sched_start, c.row) < (cur.sched_start, cur.row):  # type: ignore[operator]
            firsts[(c.room, c.day)] = c
    firsts = {k: c for k, c in firsts.items() if c.in_room is not None}

    def build(key: str, items: list[Case]) -> FirstCase:
        delays = [minutes(c.sched_start, c.in_room) for c in items]  # type: ignore[arg-type]
        ok = sum(d <= pol.grace_minutes for d in delays)
        late = [d for d in delays if d > pol.grace_minutes]
        return FirstCase(key, len(items), ok, ok / len(items) if items else None, mean(late))

    items = list(firsts.values())
    rooms = sorted({c.room for c in items})
    return build("All rooms", items), [build(r, [c for c in items if c.room == r])
                                       for r in rooms]


@dataclass(frozen=True)
class Turnover:
    overall: Dist
    rooms: list[Dist]
    over_cap: int
    overlaps: int


def turnovers(cases: list[Case], pol: Policy) -> Turnover:
    """Wheels-out to next wheels-in, same room and day. Gaps over the cap are left out and
    counted; gaps below zero are overlaps and are counted (see OR002)."""
    groups: dict[tuple[str, date], list[Case]] = defaultdict(list)
    for c in cases:
        if c.day is not None and not c.cancelled and interval(c) is not None:
            groups[(c.room, c.day)].append(c)
    gaps: dict[str, list[float]] = defaultdict(list)
    over = neg = 0
    for (room, _), items in sorted(groups.items()):
        items.sort(key=lambda x: (x.in_room, x.row))
        for a, b in zip(items, items[1:], strict=False):
            g = minutes(a.out_room, b.in_room)  # type: ignore[arg-type]
            if g < 0:
                neg += 1
            elif g > pol.turnover_cap:
                over += 1
            else:
                gaps[room].append(g)
    allv = [g for v in gaps.values() for g in v]
    return Turnover(dist("All rooms", allv), [dist(r, v) for r, v in sorted(gaps.items())],
                    over, neg)


@dataclass(frozen=True)
class Overtime:
    key: str
    room_days: int
    days_over: int
    total_minutes: float
    mean_per_day: float | None
    max_minutes: float


def overtime(cases: list[Case], pol: Policy) -> tuple[Overtime, list[Overtime]]:
    """In-room minutes after the staffed end, on staffed days. Emergency cases are left out
    unless the policy includes them."""
    ivs: dict[tuple[str, date], list[tuple[datetime, datetime]]] = defaultdict(list)
    for c in cases:
        iv = interval(c)
        if iv is None or c.day is None or c.cancelled or not staffed_day(c.day, pol):
            continue
        if c.case_type == "emergency" and not pol.overtime_emergency:
            continue
        ivs[(c.room, c.day)].append(iv)
    per = {k: covered(v, at(k[1], pol.staffed_end), max(b for _, b in v))
           for k, v in ivs.items()}

    def build(key: str, keys: list[tuple[str, date]]) -> Overtime:
        vals = [per[k] for k in keys]
        return Overtime(key, len(keys), sum(v > 0 for v in vals), sum(vals),
                        sum(vals) / len(vals) if vals else None, max(vals, default=0.0))

    keys = sorted(per)
    rooms = sorted({r for r, _ in keys})
    return build("All rooms", keys), [build(r, [k for k in keys if k[0] == r]) for r in rooms]


@dataclass(frozen=True)
class Cancellations:
    booked: int  # elective and add-on cases on the day, earlier cancels not counted
    same_day: int
    earlier: int
    rate: float | None
    reasons: list[tuple[str, int, float]]
    services: list[tuple[str, int, int, float | None]]


def cancellations(cases: list[Case]) -> Cancellations:
    """Same-day cancellation rate. A cancelled row is a same-day cancel unless its cancel_date
    is before the surgery date; those are counted separately and leave the denominator."""
    pool = [c for c in cases if c.case_type != "emergency" and c.day is not None]
    earlier = [c for c in pool if c.cancelled and c.cancel_date and c.cancel_date < c.day]
    live = [c for c in pool if c not in earlier]
    same = [c for c in live if c.cancelled]
    reasons: dict[str, int] = defaultdict(int)
    names: dict[str, str] = {}
    for c in same:
        raw = c.cancel_reason or NO_REASON
        names.setdefault(raw.casefold(), raw)
        reasons[raw.casefold()] += 1
    rrows = sorted(((names[k], n, n / len(same)) for k, n in reasons.items()),
                   key=lambda t: (-t[1], t[0]))
    svc: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    snames: dict[str, str] = {}
    for c in live:
        raw = c.service or "(none)"
        snames.setdefault(raw.casefold(), raw)
        svc[raw.casefold()][0] += 1
        svc[raw.casefold()][1] += c.cancelled
    srows = sorted(((snames[k], a, b, b / a) for k, (a, b) in svc.items()),
                   key=lambda t: (-t[1], t[0]))
    return Cancellations(len(live), len(same), len(earlier),
                         len(same) / len(live) if live else None, rrows, srows)
