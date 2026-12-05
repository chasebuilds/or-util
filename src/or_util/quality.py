"""Data-quality rules OR001 to OR012. A flag says "review this", not "this is wrong"."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from or_util.model import WEEKDAYS, Case, Dataset, Flag, Policy
from or_util.stats import median
from or_util.timing import actual_minutes, interval, staffed_day

RULES = {
    "OR001": ("Times out of order", "error"),
    "OR002": ("Cases overlap in one room", "warning"),
    "OR003": ("Surgeon in two rooms at once", "warning"),
    "OR004": ("Times missing for a completed case", "error"),
    "OR005": ("Cancelled case has an in-room time", "error"),
    "OR006": ("Case duration outlier", "warning"),
    "OR007": ("Block has no owner", "warning"),
    "OR008": ("Outside staffed hours, no emergency flag", "warning"),
    "OR009": ("Duplicate case id", "warning"),
    "OR010": ("Date after the as-of date", "error"),
    "OR011": ("Value could not be read", "error"),
    "OR012": ("Case type not recognized", "warning"),
}
# Cases left out of the metrics when the rule fires (OR011: a case with no usable date).
LEFT_OUT_RULES = frozenset({"OR001", "OR005", "OR009", "OR010"})


@dataclass(frozen=True)
class Checked:
    flags: list[Flag]
    dropped: frozenset[int]  # case rows left out of everything (duplicate, future, no date)
    no_timing: frozenset[int]  # case rows left out of timing metrics (OR001, OR005)


def _times(c: Case) -> list[tuple[str, object]]:
    return [("in_room", c.in_room), ("incision", c.incision), ("close", c.close),
            ("out_of_room", c.out_room)]


def check(ds: Dataset, as_of: date) -> Checked:
    pol: Policy = ds.policy
    raw: list[tuple[str, str, int, str, str]] = []  # rule, source, row, subject, message

    def add(rule: str, source: str, row: int, subject: str, msg: str) -> None:
        raw.append((rule, source, row, subject, msg))

    dropped: set[int] = set()
    no_timing: set[int] = set()
    for c in ds.cases:
        if c.bad:
            add("OR011", "cases", c.row, c.case_id, "could not read: " + ", ".join(c.bad))
        if not c.type_known:
            add("OR012", "cases", c.row, c.case_id,
                "case type not recognized, treated as elective")
        if c.day is None:
            dropped.add(c.row)
    seen: dict[str, int] = {}
    for c in ds.cases:
        if c.case_id in seen:
            add("OR009", "cases", c.row, c.case_id,
                f"case id already used on line {seen[c.case_id]}; this row is left out")
            dropped.add(c.row)
        else:
            seen[c.case_id] = c.row
    for c in ds.cases:
        if c.day is not None and c.day > as_of and c.row not in dropped:
            add("OR010", "cases", c.row, c.case_id,
                f"date {c.day} is after the as-of date {as_of}; this row is left out")
            dropped.add(c.row)
    live = [c for c in ds.cases if c.row not in dropped]

    for c in live:
        if c.cancelled:
            if c.in_room is not None:
                add("OR005", "cases", c.row, c.case_id,
                    f"cancelled but in_room is {c.in_room:%H:%M}; left out of timing metrics")
                no_timing.add(c.row)
            continue
        present = [(n, t) for n, t in _times(c) if t is not None]
        for (n1, t1), (n2, t2) in zip(present, present[1:], strict=False):
            if t2 < t1:  # type: ignore[operator]
                add("OR001", "cases", c.row, c.case_id,
                    f"{n2} is before {n1}; left out of timing metrics")
                no_timing.add(c.row)
                break
        missing = [n for n, t in _times(c) if t is None and n not in c.bad]
        if missing:
            add("OR004", "cases", c.row, c.case_id, "completed case is missing " +
                ", ".join(missing))
        if c.case_type != "emergency" and c.in_room is not None and c.day is not None:
            mins = c.in_room.hour * 60 + c.in_room.minute
            if (not staffed_day(c.in_room.date(), pol)
                    or not pol.staffed_start <= mins < pol.staffed_end):
                add("OR008", "cases", c.row, c.case_id,
                    f"in room at {c.in_room:%a %H:%M}, outside staffed hours, "
                    f"case type is {c.case_type}")

    timed = [c for c in live if not c.cancelled and c.row not in no_timing]
    by_proc: dict[str, list[float]] = defaultdict(list)
    for c in timed:
        d = actual_minutes(c, pol.basis)
        if d is not None and c.procedure:
            by_proc[c.procedure.casefold()].append(d)
    for c in timed:
        d = actual_minutes(c, pol.basis)
        if d is None:
            if c.in_room is not None and c.out_room is not None and pol.basis == "room":
                add("OR006", "cases", c.row, c.case_id, "in-room to out-of-room is not positive")
            continue
        peers = by_proc.get(c.procedure.casefold(), []) if c.procedure else []
        med = median(peers) if len(peers) >= pol.outlier_min_n else None
        why = ""
        if d < pol.min_case_minutes:
            why = f"{d:.0f} min is under the {pol.min_case_minutes:g} min floor"
        elif d > pol.max_case_minutes:
            why = f"{d:.0f} min is over the {pol.max_case_minutes:g} min ceiling"
        elif med and (d > pol.outlier_ratio * med or d < med / pol.outlier_ratio):
            why = f"{d:.0f} min against a median of {med:.0f} for {c.procedure}"
        if why:
            add("OR006", "cases", c.row, c.case_id, why)

    groups: dict[tuple[str, date], list[Case]] = defaultdict(list)
    sgroups: dict[tuple[str, date], list[Case]] = defaultdict(list)
    for c in timed:
        if interval(c) is None or c.day is None:
            continue
        groups[(c.room, c.day)].append(c)
        if c.surgeon:
            sgroups[(c.surgeon, c.day)].append(c)
    for (room, _), items in groups.items():
        items.sort(key=lambda x: (x.in_room, x.row))
        latest, latest_case = items[0].out_room, items[0]
        for c in items[1:]:
            if c.in_room < latest:  # type: ignore[operator]
                add("OR002", "cases", c.row, c.case_id,
                    f"in room {c.in_room:%H:%M} while {latest_case.case_id} is in {room} "
                    f"until {latest:%H:%M}")  # type: ignore[str-format]
            if c.out_room > latest:  # type: ignore[operator]
                latest, latest_case = c.out_room, c
    for (surg, _), items in sgroups.items():
        items.sort(key=lambda x: (x.in_room, x.row))
        for i, c in enumerate(items):
            for p in items[:i]:
                if p.room != c.room and p.out_room > c.in_room:  # type: ignore[operator]
                    add("OR003", "cases", c.row, c.case_id,
                        f"{surg} is in {c.room} at {c.in_room:%H:%M} and in {p.room} "
                        f"({p.case_id}) until {p.out_room:%H:%M}")  # type: ignore[str-format]
                    break

    for b in ds.blocks:
        label = f"{b.room} {b.day or WEEKDAYS[b.weekday or 0]}"
        if b.bad:
            add("OR011", "blocks", b.row, label, "could not read: " + ", ".join(b.bad))
        if not b.owner:
            add("OR007", "blocks", b.row, label, "block row has no owner")

    order = {r: i for i, r in enumerate(RULES)}
    raw.sort(key=lambda t: (order[t[0]], t[1], t[2], t[3]))
    counts: dict[str, int] = defaultdict(int)
    flags = []
    for rule, source, row, subject, msg in raw:
        counts[rule] += 1
        flags.append(Flag(f"{rule}-{counts[rule]:03d}", rule, RULES[rule][1], source, row,
                          subject, msg))
    return Checked(flags, frozenset(dropped), frozenset(no_timing))

