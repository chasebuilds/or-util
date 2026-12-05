"""Small hand-built case sets for tests. Everything is synthetic."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, time, timedelta

from or_util.analysis import analyze
from or_util.model import Block, Case, Dataset, Policy

AS_OF = date(2027, 6, 30)
D0 = date(2026, 3, 2)  # a Monday


def hm(text: str, day: date = D0) -> datetime:
    h, m = text.split(":")
    return datetime.combine(day, time(int(h), int(m)))


def mins(text: str) -> int:
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def policy(**kw) -> Policy:
    return replace(Policy(), **kw)


class Builder:
    """Collect cases and blocks with auto-incrementing line numbers (the header is line 1)."""

    def __init__(self) -> None:
        self.cases: list[Case] = []
        self.blocks: list[Block] = []

    def case(self, cid: str | None = None, *, day: date = D0, room: str = "OR1",
             surgeon: str = "S01", service: str = "Orthopedics",
             procedure: str = "Knee arthroscopy", ctype: str = "elective",
             sched: tuple[str, str] | None = None, io: tuple[str, str] | None = None,
             booked: float | None = None, cancelled: bool = False, reason: str = "",
             **over) -> Case:
        row = len(self.cases) + 2
        kw = {"row": row, "case_id": cid or f"C{row:03d}", "day": day, "room": room,
              "surgeon": surgeon, "service": service, "procedure": procedure,
              "case_type": ctype, "booked": booked, "cancelled": cancelled,
              "cancel_reason": reason}
        if sched:
            kw["sched_start"], kw["sched_end"] = hm(sched[0], day), hm(sched[1], day)
        if io:
            a, b = hm(io[0], day), hm(io[1], day)
            kw.update(in_room=a, out_room=b, incision=a + timedelta(minutes=10),
                      close=b - timedelta(minutes=5))
        kw.update(over)
        c = Case(**kw)
        self.cases.append(c)
        return c

    def block(self, *, room: str = "OR1", day: date | None = D0, weekday: int | None = None,
              start: str = "07:30", end: str = "15:30", owner: str = "Orthopedics",
              release_days: int | None = None, released: date | None = None, **over) -> Block:
        row = len(self.blocks) + 2
        b = Block(row=row, room=room, day=None if weekday is not None else day,
                  weekday=weekday, start=mins(start), end=mins(end), owner=owner,
                  release_days=release_days, released=released, **over)
        self.blocks.append(b)
        return b

    def dataset(self, pol: Policy | None = None) -> Dataset:
        return Dataset(list(self.cases), list(self.blocks), pol or Policy())

    def run(self, pol: Policy | None = None, as_of: date = AS_OF):
        return analyze(self.dataset(pol), as_of)


def rules(an) -> list[str]:
    return [f.rule for f in an.flags]


def rich(days: int = 30, org: str = "Test Co") -> Builder:
    """Thirty weekdays of clean cases in two rooms, with blocks, one of every measure."""
    b = Builder()
    for d in range(days):
        day = D0 + timedelta(days=d + 2 * (d // 5))
        if day.weekday() > 4:
            continue
        b.block(room="OR1", day=day, owner="Orthopedics", release_days=7)
        b.block(room="OR2", day=day, owner="S04", release_days=7)
        for k, (s, e) in enumerate((("07:30", "09:00"), ("09:30", "11:00"), ("11:30", "13:00"))):
            b.case(day=day, room="OR1", surgeon="S01", service="Orthopedics",
                   procedure="Knee arthroscopy", sched=(s, e), booked=90,
                   io=(f"{int(s[:2]):02d}:{int(s[3:]) + 3 + k:02d}", e))
        b.case(day=day, room="OR2", surgeon="S04", service="General Surgery",
               procedure="Appendectomy", sched=("07:30", "09:00"), booked=60,
               io=("07:30", "08:40"))
    b.case(day=D0, room="OR2", surgeon="S04", service="General Surgery",
           procedure="Appendectomy", sched=("10:00", "11:00"), booked=60, cancelled=True,
           reason="Patient illness")
    return b
