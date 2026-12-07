"""Seeded synthetic OR case generator. Nothing here is, or is derived from, real patients."""

from __future__ import annotations

import csv
import io
import math
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

SEED = 20261215
START = date(2026, 8, 3)  # a Monday
WEEKS = 10
END = START + timedelta(weeks=WEEKS)  # exclusive; the last case day is Sunday 2026-10-11
AS_OF = date(2026, 10, 15)
FUTURE_DAYS = (date(2026, 10, 19), date(2026, 10, 20), date(2026, 10, 22))
CASE_COLUMNS = ("case_id", "date", "room", "surgeon", "service", "procedure", "case_type",
                "scheduled_start", "scheduled_end", "booked_minutes", "in_room", "incision",
                "close", "out_of_room", "cancelled", "cancel_reason", "anesthesia_type")
BLOCK_COLUMNS = ("room", "date", "weekday", "start", "end", "owner", "release_days",
                 "released_date")
TS = "%Y-%m-%d %H:%M"
RELEASE_DAYS = 7
OVERFLOW_ROOM = "OR6"  # add-ons and emergencies; no block

SURGEONS = {"S01": "Orthopedics", "S02": "Orthopedics", "S03": "Orthopedics",
            "S04": "General Surgery", "S05": "General Surgery", "S06": "General Surgery",
            "S07": "Urology", "S08": "Urology", "S09": "Gynecology", "S10": "Gynecology",
            "S11": "ENT", "S12": "ENT"}
ONCALL = {"S13": "General Surgery", "S14": "Orthopedics", "S15": "General Surgery",
          "S16": "Orthopedics"}
# service -> procedure -> (median in-room minutes, anesthesia type)
PROCS = {
    "Orthopedics": {"Knee arthroscopy": (75, "general"),
                    "Total knee replacement": (140, "regional"),
                    "ACL repair": (120, "general"), "Carpal tunnel release": (40, "MAC")},
    "General Surgery": {"Laparoscopic cholecystectomy": (85, "general"),
                        "Inguinal hernia repair": (70, "general"),
                        "Appendectomy": (60, "general"), "Colon resection": (170, "general")},
    "Urology": {"Cystoscopy": (35, "MAC"), "Ureteroscopy": (70, "general"),
                "Prostate resection": (95, "regional")},
    "Gynecology": {"Hysterectomy": (120, "general"), "Laparoscopy": (65, "general"),
                   "Dilation and curettage": (30, "MAC")},
    "ENT": {"Tonsillectomy": (50, "general"), "Sinus surgery": (90, "general"),
            "Tympanostomy tubes": (30, "MAC")},
}
ONCALL_PROCS = {
    "General Surgery": {"Appendectomy": (60, "general"), "Laparotomy": (150, "general")},
    "Orthopedics": {"Fracture fixation": (110, "regional"),
                    "Hip fracture repair": (105, "regional")},
}
BOOK = {"S05": 0.65, "S09": 1.5, "S01": 1.25, "S06": 0.8, "S12": 0.7}  # booked minutes vs typical
PACE = {"S05": 1.2}  # S05 also runs slower than the typical case
LATE_FIRST = {"S03": 0.6}  # chance the first case starts late; 0.12 for everyone else
CANCEL_REASONS = (("Patient not ready", 3), ("Patient illness", 3), ("Surgeon unavailable", 1),
                  ("No bed available", 2), ("Equipment unavailable", 1),
                  ("Patient did not arrive", 2))
OVERRUN_REASON = "Prior case ran over"
DAY_START, DAY_END, MID = 450, 930, 690
ALL_DAY = (0, 1, 2, 3, 4)
# (room, weekdays, start, end, owner); an owner is a service or a surgeon code
BLOCKS = (
    ("OR1", ALL_DAY, DAY_START, DAY_END, "Orthopedics"),
    ("OR2", ALL_DAY, DAY_START, DAY_END, "General Surgery"),
    ("OR3", (0, 2), DAY_START, DAY_END, "Urology"),
    ("OR3", (1, 3), DAY_START, DAY_END, "Gynecology"),
    ("OR3", (4,), DAY_START, MID, "Urology"),
    ("OR3", (4,), MID, DAY_END, "Gynecology"),
    ("OR4", (0, 1, 3), DAY_START, DAY_END, "ENT"),
    ("OR4", (2,), DAY_START, DAY_END, "S07"),
    ("OR4", (4,), DAY_START, DAY_END, "S02"),
    ("OR5", (0, 2, 4), DAY_START, DAY_END, "Gynecology"),
    ("OR5", (1, 3), DAY_START, DAY_END, "S11"),
)
WEEKDAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri")

# rule -> number of flagged rows the generator plants on purpose
PLANTED = {"OR001": 4, "OR002": 3, "OR003": 3, "OR004": 4, "OR005": 3, "OR006": 4, "OR007": 2,
           "OR008": 3, "OR009": 4, "OR010": 3, "OR011": 4, "OR012": 3}

POLICY_TOML = """org_name = "Synthetic Community Hospital (fictional)"
as_of = 2026-10-15             # future-date check (OR010) uses this; omit to use today

[day]
staffed_start = "07:30"        # staffed day for room utilization, overtime and OR008
staffed_end = "15:30"
staffed_days = ["Mon", "Tue", "Wed", "Thu", "Fri"]

[blocks]
turnover_credit_minutes = 30   # credit for the gap before the next case in the block
count_released_time = false    # time released before the deadline stays out of the denominator

[starts]
grace_minutes = 5              # first case is on time when in-room is within this of schedule

[turnover]
cap_minutes = 120              # wheels-out to wheels-in gaps over this are left out

[overtime]
include_emergency = false      # emergency cases do not count as overtime

[estimate]
basis = "room"                 # "room" = in-room to out-of-room, "procedure" = incision to close
within_minutes = 15            # a case is accurate when within this many minutes
min_history = 3                # earlier cases needed before a history median is used

[flags]
min_case_minutes = 10          # OR006: duration floor
max_case_minutes = 600         # OR006: duration ceiling
outlier_ratio = 3.0            # OR006: over this many times, or under 1/this of, the median
outlier_min_n = 8              # OR006: cases of a procedure needed for the median check
"""


@dataclass
class Sim:
    day: date
    room: str
    surgeon: str
    service: str
    procedure: str
    ctype: str
    ss: datetime
    se: datetime
    booked: int
    anesthesia: str
    in_room: datetime | None = None
    incision: datetime | None = None
    close: datetime | None = None
    out_room: datetime | None = None
    cancelled: bool = False
    reason: str = ""
    case_id: str = ""


def _at(day: date, mins: float) -> datetime:
    return datetime.combine(day, datetime.min.time()) + timedelta(minutes=mins)


def _m(n: float) -> timedelta:
    return timedelta(minutes=n)


class _Sim:
    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.cases: list[Sim] = []
        self.released: list[tuple[str, date, int, int, str, date]] = []
        self.normal: list[tuple[str, date, int, int]] = []

    def booked(self, surgeon: str, median: float) -> int:
        f = BOOK.get(surgeon, 1.0) * self.rng.uniform(0.95, 1.05)
        return max(15, round(median * f / 15) * 15)

    def execute(self, c: Sim, prev_out: datetime | None, surgeon: str) -> datetime | None:
        """Fill in the actual times (or a cancel); return the room's new last wheels-out."""
        rng = self.rng
        if prev_out is None:
            late = rng.random() < LATE_FIRST.get(surgeon, 0.12)
            in_room = max(c.ss + _m(rng.randint(8, 35) if late else rng.randint(-8, 4)),
                          _at(c.day, DAY_START))
        else:
            turn = max(15, round(rng.lognormvariate(math.log(32), 0.28)))
            in_room = max(prev_out + _m(turn), c.ss - _m(10))
        if in_room > _at(c.day, 15 * 60):
            c.cancelled, c.reason = True, OVERRUN_REASON
            return prev_out
        if rng.random() < 0.045:
            names, weights = zip(*CANCEL_REASONS, strict=True)
            c.cancelled, c.reason = True, rng.choices(names, weights)[0]
            return prev_out
        median = self.median(c)
        room_min = max(12, min(400, round(median * PACE.get(surgeon, 1.0)
                                          * rng.lognormvariate(0, 0.16))))
        a, b = rng.randint(8, 18), rng.randint(5, 12)
        if a + b + 5 > room_min:
            a, b = room_min // 4, room_min // 6
        c.in_room, c.out_room = in_room, in_room + _m(room_min)
        c.incision, c.close = in_room + _m(a), c.out_room - _m(b)
        return c.out_room

    @staticmethod
    def median(c: Sim) -> float:
        table = PROCS.get(c.service, {}) | ONCALL_PROCS.get(c.service, {})
        return table[c.procedure][0]

    def run_block(self, room: str, day: date, start: int, end: int, surgeon: str,
                  room_out: dict[str, datetime]) -> None:
        rng = self.rng
        svc = SURGEONS[surgeon]
        procs = list(PROCS[svc])
        target = rng.uniform(0.65, 0.95) * (end - start)
        cursor, plan = start, []
        while len(plan) < 9:
            p = rng.choice(procs)
            b = self.booked(surgeon, PROCS[svc][p][0])
            if cursor + b > start + target:
                break
            plan.append((p, b, cursor))
            cursor += b + 30
        prev = room_out.get(room)
        for p, b, ss in plan:
            c = Sim(day, room, surgeon, svc, p, "elective", _at(day, ss), _at(day, ss + b), b,
                    PROCS[svc][p][1])
            prev = self.execute(c, prev, surgeon)
            self.cases.append(c)
        if prev is not None:
            room_out[room] = prev

    def weekday(self, day: date) -> None:
        rng = self.rng
        today = [b for b in BLOCKS if day.weekday() in b[1]]
        used = {b[4] for b in today if b[4] in SURGEONS}
        room_out: dict[str, datetime] = {}
        for room, _, start, end, owner in today:
            if owner in SURGEONS:
                surgeon = owner
            else:
                free = [s for s, v in SURGEONS.items() if v == owner and s not in used]
                surgeon = rng.choice(free) if free else ""
                used.add(surgeon)
            roll = rng.random()
            if roll < 0.12:
                gap = rng.randint(8, 14) if rng.random() < 0.7 else rng.randint(1, 6)
                self.released.append((room, day, start, end, owner, day - timedelta(days=gap)))
                if rng.random() < 0.7:
                    free = [s for s, v in SURGEONS.items() if s not in used and v != owner]
                    if free:
                        pick = rng.choice(free)
                        used.add(pick)
                        self.run_block(room, day, start, end, pick, room_out)
            elif roll < 0.16 or not surgeon:
                continue
            else:
                self.normal.append((room, day, start, end))
                self.run_block(room, day, start, end, surgeon, room_out)

    def overflow(self, day: date) -> None:
        """Add-ons (weekdays, daytime) and emergencies (any hour) in the overflow room."""
        rng = self.rng
        reqs: list[tuple[datetime, str, str, str]] = []
        weekday = day.weekday() < 5
        for _ in range(rng.choice([0, 0, 1, 1, 2]) if weekday else 0):
            s = rng.choice(list(ONCALL))
            p = rng.choice(list(ONCALL_PROCS[ONCALL[s]]))
            reqs.append((_at(day, 9 * 60 + 15 * rng.randrange(16)), s, p, "add-on"))
        for _ in range(rng.choice([1, 2, 2, 3]) if weekday else rng.choice([1, 2])):
            s = rng.choice(list(ONCALL))
            p = rng.choice(list(ONCALL_PROCS[ONCALL[s]]))
            reqs.append((_at(day, 15 * rng.randrange(21 * 4)), s, p, "emergency"))
        prev: datetime | None = None
        for ss, s, p, kind in sorted(reqs):
            svc = ONCALL[s]
            med, anes = ONCALL_PROCS[svc][p]
            b = self.booked(s, med)
            c = Sim(day, OVERFLOW_ROOM, s, svc, p, kind, ss, ss + _m(b), b, anes)
            delay = _m(rng.randint(0, 20))
            in_room = ss + delay if prev is None else max(ss + delay, prev + _m(
                rng.randint(25, 45)))
            room_min = max(15, round(med * rng.lognormvariate(0, 0.2)))
            out = in_room + _m(room_min)
            if out >= _at(day + timedelta(days=1), 0) or (
                    kind == "add-on" and in_room >= _at(day, 15 * 60)):
                continue
            c.in_room, c.out_room = in_room, out
            c.incision, c.close = in_room + _m(12), out - _m(8)
            prev = out
            self.cases.append(c)


def simulate(rng: random.Random) -> _Sim:
    sim = _Sim(rng)
    for k in range(WEEKS * 7):
        day = START + timedelta(days=k)
        if day.weekday() < 5:
            sim.weekday(day)
        sim.overflow(day)
    sim.cases.sort(key=lambda c: (c.day, c.ss, c.room))
    return sim


def _overlap_min(a: Sim, b: Sim) -> float:
    assert a.in_room and a.out_room and b.in_room and b.out_room
    return (min(a.out_room, b.out_room) - max(a.in_room, b.in_room)).total_seconds() / 60


def _plant_times(rng: random.Random, sim: _Sim) -> set[int]:
    """OR001 to OR006 on case objects. Returns the ids (id()) of cases already damaged."""
    cases = sim.cases
    used: set[int] = set()
    clean = [c for c in cases if not c.cancelled and c.ctype == "elective"
             and c.room != OVERFLOW_ROOM]
    rd: dict[tuple[str, date], list[Sim]] = {}
    for c in clean:
        rd.setdefault((c.room, c.day), []).append(c)
    for items in rd.values():
        items.sort(key=lambda x: x.in_room)  # type: ignore[arg-type,return-value]

    def pick(cands: list[Sim], n: int) -> list[Sim]:
        pool = [c for c in cands if id(c) not in used]
        chosen = rng.sample(pool, n)
        used.update(id(c) for c in chosen)
        return chosen

    # OR002: shift a later case back so it starts before the previous case leaves
    pairs = [(a, b) for items in rd.values() for a, b in zip(items, items[1:], strict=False)
             if (a.out_room - a.in_room).total_seconds() > 40 * 60]  # type: ignore[operator]
    done2 = done3 = 0
    for a, b in rng.sample(pairs, len(pairs)):
        if id(a) in used or id(b) in used:
            continue
        shift = _m((b.in_room - a.out_room).total_seconds() / 60 + 15)  # type: ignore[operator]
        b.in_room, b.incision, b.close, b.out_room = (
            b.in_room - shift, b.incision - shift, b.close - shift,  # type: ignore[operator]
            b.out_room - shift)  # type: ignore[operator]
        used.update((id(a), id(b)))
        done2 += 1
        if done2 == PLANTED["OR002"]:
            break
    # OR001: times out of order
    for i, c in enumerate(pick(clean, PLANTED["OR001"])):
        if i == 0:
            c.in_room, c.incision = c.incision, c.in_room
        elif i == 1:
            c.close = c.incision - _m(5)  # type: ignore[operator]
        elif i == 2:
            c.out_room = c.close - _m(4)  # type: ignore[operator]
        else:
            c.incision = c.in_room - _m(6)  # type: ignore[operator]
    # OR004: a completed case missing one time
    for i, c in enumerate(pick(clean, PLANTED["OR004"])):
        setattr(c, ("incision", "close", "out_room", "in_room")[i], None)
    # OR005: a cancelled case with an in-room time
    cancelled = [c for c in cases if c.cancelled and c.room != OVERFLOW_ROOM]
    for c in pick(cancelled, PLANTED["OR005"]):
        c.in_room = c.ss + _m(7)
    # OR006: two very long and two very short cases
    last = [items[-1] for items in rd.values()
            if items[-1].in_room is not None
            and items[-1].in_room.hour * 60 + items[-1].in_room.minute <= 13 * 60 + 50]
    for c in pick(last, 2):
        c.out_room = c.in_room + _m(605)  # type: ignore[operator]
        c.close = c.out_room - _m(8)
    for c in pick(clean, 2):
        c.incision, c.close, c.out_room = (c.in_room + _m(1), c.in_room + _m(3),  # type: ignore[operator]
                                           c.in_room + _m(4))  # type: ignore[operator]
    # OR003: give a case the surgeon who is operating in another room at the same time
    by_day: dict[date, list[Sim]] = {}
    for c in cases:
        if not c.cancelled and c.in_room and c.out_room and c.room != OVERFLOW_ROOM:
            by_day.setdefault(c.day, []).append(c)
    cand = []
    for items in by_day.values():
        for x in items:
            for y in items:
                if (x is not y and x.room != y.room and x.surgeon != y.surgeon
                        and id(x) not in used and id(y) not in used
                        and x in clean and y in clean and _overlap_min(x, y) >= 20
                        and sum(_overlap_min(y, z) > 0 for z in items
                                if z.surgeon == x.surgeon) == 1):
                    cand.append((x, y))
    for x, y in rng.sample(cand, len(cand)):
        if id(x) in used or id(y) in used:
            continue
        y.surgeon, y.service = x.surgeon, x.service
        used.update((id(x), id(y)))
        done3 += 1
        if done3 == PLANTED["OR003"]:
            break
    return used


def _free(cases: list[Sim], day: date, start: datetime, end: datetime) -> bool:
    return all(c.room != OVERFLOW_ROOM or c.day != day or not c.in_room or not c.out_room
               or c.out_room + _m(30) <= start or end + _m(30) <= c.in_room for c in cases)


def _slot(cases: list[Sim], day: date, mins: int, length: float) -> tuple[date, datetime]:
    """The first free overflow-room start at or near `mins`, trying a week later when busy."""
    while day < END - timedelta(days=1):
        for off in (0, 30, -30, 60, -60, 90, -90, 120, -120):
            ss = _at(day, mins + off)
            if _free(cases, day, ss, ss + _m(length)):
                return day, ss
        day += timedelta(days=7)
    raise AssertionError("no free slot for the after-hours case")


def _plant_after_hours(rng: random.Random, sim: _Sim) -> None:
    """OR008: non-emergency cases in the overflow room on a weekend and after 18:00."""
    specs = [(date(2026, 8, 15), 8 * 60, "elective"), (date(2026, 9, 20), 10 * 60 + 30,
                                                       "elective"),
             (date(2026, 9, 1), 18 * 60 + 40, "add-on")]
    for day, mins, kind in specs[: PLANTED["OR008"]]:
        s = rng.choice(list(ONCALL))
        svc = ONCALL[s]
        p = rng.choice(list(ONCALL_PROCS[svc]))
        med, anes = ONCALL_PROCS[svc][p]
        day, ss = _slot(sim.cases, day, mins, med * 2)
        c = Sim(day, OVERFLOW_ROOM, s, svc, p, kind, ss, ss + _m(med), med, anes)
        c.in_room = ss + _m(rng.randint(0, 10))
        c.out_room = c.in_room + _m(med)
        c.incision, c.close = c.in_room + _m(12), c.out_room - _m(8)
        sim.cases.append(c)


def _row(c: Sim) -> dict[str, str]:
    def t(x: datetime | None) -> str:
        return x.strftime(TS) if x else ""

    return {"case_id": c.case_id, "date": c.day.isoformat(), "room": c.room,
            "surgeon": c.surgeon, "service": c.service, "procedure": c.procedure,
            "case_type": c.ctype, "scheduled_start": t(c.ss), "scheduled_end": t(c.se),
            "booked_minutes": str(c.booked), "in_room": t(c.in_room), "incision": t(c.incision),
            "close": t(c.close), "out_of_room": t(c.out_room),
            "cancelled": "yes" if c.cancelled else "no", "cancel_reason": c.reason,
            "anesthesia_type": c.anesthesia}


def _block_rows(sim: _Sim, rng: random.Random) -> list[dict[str, str]]:
    rows = []
    for room, days, s, e, owner in BLOCKS:
        for d in days:
            rows.append({"room": room, "date": "", "weekday": WEEKDAY_NAMES[d],
                         "start": f"{s // 60:02d}:{s % 60:02d}",
                         "end": f"{e // 60:02d}:{e % 60:02d}", "owner": owner,
                         "release_days": str(RELEASE_DAYS), "released_date": ""})
    dated = []
    for room, day, s, e, owner, rel in sim.released:
        dated.append((day, room, s, e, owner, rel.isoformat()))
    pool = [t for t in sim.normal if t[0] == "OR5"]
    for room, day, s, e in rng.sample(pool, PLANTED["OR007"]):
        dated.append((day, room, s, e, "", ""))  # OR007: block row with no owner
    for day, room, s, e, owner, rel in sorted(dated):
        rows.append({"room": room, "date": day.isoformat(), "weekday": "",
                     "start": f"{s // 60:02d}:{s % 60:02d}", "end": f"{e // 60:02d}:{e % 60:02d}",
                     "owner": owner, "release_days": str(RELEASE_DAYS),
                     "released_date": rel})
    return rows


def generate_all(seed: int = SEED) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Return (case rows, block rows) as strings in file order. Deterministic for a seed."""
    rng = random.Random(seed)
    sim = simulate(rng)
    used = _plant_times(rng, sim)
    _plant_after_hours(rng, sim)
    sim.cases.sort(key=lambda c: (c.day, c.ss, c.room, c.surgeon))
    for i, c in enumerate(sim.cases, start=1):
        c.case_id = f"C{i:06d}"
    used_ids = {c.case_id for c in sim.cases if id(c) in used}
    rows = [_row(c) for c in sim.cases]
    by_id = {r["case_id"]: r for r in rows}
    free = [r for r in rows if r["case_id"] not in used_ids and r["cancelled"] == "no"
            and r["room"] != OVERFLOW_ROOM and r["case_type"] == "elective" and r["in_room"]
            and r["incision"] and r["close"] and r["out_of_room"]]

    def pick(n: int) -> list[dict[str, str]]:
        chosen = rng.sample([r for r in free if r["case_id"] not in used_ids], n)
        used_ids.update(r["case_id"] for r in chosen)
        return chosen

    # OR011: a value that cannot be read
    for i, r in enumerate(pick(PLANTED["OR011"])):
        key, bad = (("date", "10/12/2026"), ("in_room", "TBD"), ("booked_minutes", "abc"),
                    ("out_of_room", "25:99"))[i]
        r[key] = bad
    # OR012: case type not recognized
    for r, word in zip(pick(PLANTED["OR012"]), ("semi-urgent", "TBD", "other"), strict=True):
        r["case_type"] = word
    # OR009: the same case id twice in a row
    for r in pick(PLANTED["OR009"]):
        rows.insert(rows.index(by_id[r["case_id"]]) + 1, dict(r))
    # OR010: scheduled cases dated after the as-of date
    n = len(sim.cases)
    for i, day in enumerate(FUTURE_DAYS[: PLANTED["OR010"]]):
        s = _at(day, DAY_START + 90 * i)
        rows.append({"case_id": f"C{n + i + 1:06d}", "date": day.isoformat(),
                     "room": f"OR{i + 1}", "surgeon": f"S0{i + 1}",
                     "service": SURGEONS[f"S0{i + 1}"], "procedure": "Knee arthroscopy",
                     "case_type": "elective", "scheduled_start": s.strftime(TS),
                     "scheduled_end": (s + _m(90)).strftime(TS), "booked_minutes": "90",
                     "in_room": "", "incision": "", "close": "", "out_of_room": "",
                     "cancelled": "no", "cancel_reason": "", "anesthesia_type": "general"})
    return rows, _block_rows(sim, rng)


def generate(seed: int = SEED) -> list[dict[str, str]]:
    return generate_all(seed)[0]


def generate_blocks(seed: int = SEED) -> list[dict[str, str]]:
    return generate_all(seed)[1]


def _csv(rows: list[dict[str, str]], columns: tuple[str, ...]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def cases_csv(rows: list[dict[str, str]]) -> str:
    return _csv(rows, CASE_COLUMNS)


def blocks_csv(rows: list[dict[str, str]]) -> str:
    return _csv(rows, BLOCK_COLUMNS)


def write_demo(out_dir: str | Path, seed: int = SEED) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cases, blocks = generate_all(seed)
    files = {"cases.csv": cases_csv(cases), "blocks.csv": blocks_csv(blocks),
             "policy.toml": POLICY_TOML}
    paths = []
    for name, text in files.items():
        p = out / name
        p.write_bytes(text.encode("utf-8"))
        paths.append(p)
    return paths
