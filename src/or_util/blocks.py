"""Block schedule: expand to block days, then utilization and release status."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from or_util.model import Block, Case, Policy
from or_util.timing import at, interval, minutes, overlap

STATUSES = ("unreleased", "released on time", "released late", "released", "unowned")


@dataclass(frozen=True)
class BlockDay:
    room: str
    day: date
    start: datetime
    end: datetime
    owner: str
    release_days: int | None
    released: date | None
    row: int
    status: str
    cases: int  # completed cases of the owner that touch the block
    allocated: float
    in_block: float  # owner in-room minutes inside the block
    credit: float  # turnover credit minutes
    other: float  # in-room minutes of other owners inside the block

    @property
    def used(self) -> float:
        return min(self.in_block + self.credit, self.allocated)

    @property
    def counted(self) -> bool:
        return self.status not in ("unowned",)


@dataclass(frozen=True)
class BlockSummary:
    key: str
    block_days: int
    counted_days: int
    allocated: float
    used: float
    utilization: float | None
    other_minutes: float
    on_time: int
    late: int
    released_other: int
    unreleased: int
    unreleased_empty: int
    unowned: int


def release_status(b: Block, day: date) -> str:
    if not b.owner:
        return "unowned"
    if b.released is None:
        return "unreleased"
    if b.release_days is None:
        return "released"
    return ("released on time" if b.released <= day - timedelta(days=b.release_days)
            else "released late")


def expand(blocks: Iterable[Block], first: date | None, last: date | None,
           as_of: date) -> list[tuple[Block, date]]:
    """One (block, date) per block day. A dated row replaces recurring weekday rows for the
    same room that overlap it in time. Block rows with unreadable cells are skipped."""
    good = [b for b in blocks if not b.bad and b.start is not None and b.end is not None]
    dated = [(b, b.day) for b in good if b.day is not None and b.day <= as_of]
    out = list(dated)
    taken: dict[tuple[str, date], list[Block]] = defaultdict(list)
    for b, d in dated:
        taken[(b.room, d)].append(b)
    if first is not None and last is not None:
        day = first
        while day <= min(last, as_of):
            for b in good:
                if b.day is None and b.weekday == day.weekday():
                    clash = any(o.start < b.end and b.start < o.end  # type: ignore[operator]
                                for o in taken.get((b.room, day), []))
                    if not clash:
                        out.append((b, day))
            day += timedelta(days=1)
    return sorted(out, key=lambda t: (t[1], t[0].room, t[0].start, t[0].row))


def _owns(owner: str, c: Case) -> bool:
    o = owner.casefold()
    return o in (c.service.casefold(), c.surgeon.casefold())


def block_days(expanded: list[tuple[Block, date]], cases: Iterable[Case],
               pol: Policy) -> list[BlockDay]:
    by_room: dict[tuple[str, date], list[Case]] = defaultdict(list)
    for c in cases:
        if c.day is not None and interval(c) is not None and not c.cancelled:
            by_room[(c.room, c.day)].append(c)
    for items in by_room.values():
        items.sort(key=lambda x: (x.in_room, x.row))
    out = []
    for b, day in expanded:
        assert b.start is not None and b.end is not None
        bs, be = at(day, b.start), at(day, b.end)
        alloc = minutes(bs, be)
        status = release_status(b, day)
        mine = other = credit = 0.0
        n = 0
        items = by_room.get((b.room, day), [])
        for i, c in enumerate(items):
            iv = interval(c)
            assert iv is not None
            inside = overlap(iv, (bs, be))
            if b.owner and _owns(b.owner, c):
                if inside > 0:
                    n += 1
                mine += inside
                nxt = items[i + 1] if i + 1 < len(items) else None
                if (nxt is not None and _owns(b.owner, nxt)
                        and bs <= c.out_room < be  # type: ignore[operator]
                        and nxt.in_room < be):  # type: ignore[operator]
                    gap = minutes(c.out_room, nxt.in_room)  # type: ignore[arg-type]
                    credit += max(0.0, min(pol.turnover_credit, gap, minutes(c.out_room, be)))  # type: ignore[arg-type]
            else:
                other += inside
        out.append(BlockDay(b.room, day, bs, be, b.owner, b.release_days, b.released, b.row,
                            status, n, alloc, mine, credit, other))
    return out


def excluded(d: BlockDay, pol: Policy) -> bool:
    """Left out of the utilization denominator: unowned blocks, and blocks released on time
    (or released with no deadline) unless count_released is set. A late release stays in."""
    if d.status == "unowned":
        return True
    return d.status in ("released on time", "released") and not pol.count_released


def summarize(key: str, days: list[BlockDay], pol: Policy) -> BlockSummary:
    counted = [d for d in days if not excluded(d, pol)]
    alloc = sum(d.allocated for d in counted)
    used = sum(d.used for d in counted)
    return BlockSummary(
        key, len(days), len(counted), alloc, used, used / alloc if alloc else None,
        sum(d.other for d in days if d.status != "unowned"),
        sum(d.status == "released on time" for d in days),
        sum(d.status == "released late" for d in days),
        sum(d.status == "released" for d in days),
        sum(d.status == "unreleased" for d in days),
        sum(d.status == "unreleased" and d.cases == 0 and d.other == 0 for d in days),
        sum(d.status == "unowned" for d in days))


def summaries_by(days: list[BlockDay], pol: Policy, field: str) -> list[BlockSummary]:
    groups: dict[str, list[BlockDay]] = defaultdict(list)
    names: dict[str, str] = {}
    for d in days:
        raw = getattr(d, field) or "(no owner)"
        names.setdefault(raw.casefold(), raw)
        groups[raw.casefold()].append(d)
    return [summarize(names[k], v, pol) for k, v in sorted(groups.items())]
