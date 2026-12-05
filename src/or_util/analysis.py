"""Run every check and metric once and hold the results."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from or_util import blocks as blk
from or_util import estimate as est
from or_util import metrics as mt
from or_util.model import Case, Dataset, Flag, Policy
from or_util.quality import check


@dataclass(frozen=True)
class Analysis:
    policy: Policy
    as_of: date
    org: str
    first: date | None
    last: date | None
    totals: dict[str, int]
    flags: list[Flag]
    cases: list[Case]  # cases that count: not left out
    timed: list[Case]  # cases that count for timing metrics
    block_days: list[blk.BlockDay]
    block_all: blk.BlockSummary
    block_owners: list[blk.BlockSummary]
    block_rooms: list[blk.BlockSummary]
    room_all: mt.RoomUtil
    rooms: list[mt.RoomUtil]
    first_all: mt.FirstCase
    first_rooms: list[mt.FirstCase]
    turnover: mt.Turnover
    overtime_all: mt.Overtime
    overtime_rooms: list[mt.Overtime]
    cancel: mt.Cancellations
    accuracy_all: est.Accuracy
    by_surgeon: list[est.Accuracy]
    by_procedure: list[est.Accuracy]
    estimates: list[est.Estimate]
    backtest: est.BackTest


def analyze(ds: Dataset, as_of: date) -> Analysis:
    pol = ds.policy
    checked = check(ds, as_of)
    counted = [c for c in ds.cases if c.row not in checked.dropped]
    timed = [c for c in counted if not c.cancelled and c.row not in checked.no_timing]
    days = [c.day for c in counted if c.day is not None]
    first, last = (min(days), max(days)) if days else (None, None)
    dated = [b.day for b in ds.blocks if b.day is not None and not b.bad and b.day <= as_of]
    lo = min([d for d in (first, *dated) if d is not None], default=None)
    hi = max([d for d in (last, *dated) if d is not None], default=None)
    bdays = blk.block_days(blk.expand(ds.blocks, first or lo, last or hi, as_of), timed, pol)
    samples = est.make_samples(timed, pol)
    errors = sum(f.severity == "error" for f in checked.flags)
    totals = {
        "cases_read": len(ds.cases), "cases_used": len(counted),
        "cases_timed": sum(1 for c in timed if mt.interval(c) is not None),
        "cases_left_out": len(ds.cases) - len(counted),
        "cancelled": sum(c.cancelled for c in counted), "blocks_read": len(ds.blocks),
        "block_days": len(bdays), "rooms": len({c.room for c in counted if c.room}),
        "surgeons": len({c.surgeon for c in counted if c.surgeon}),
        "flags": len(checked.flags), "errors": errors,
        "warnings": len(checked.flags) - errors,
    }
    room_all, rooms = mt.room_utilization(timed, bdays, pol)
    first_all, first_rooms = mt.first_case_starts(timed, pol)
    ot_all, ot_rooms = mt.overtime(timed, pol)
    return Analysis(
        pol, as_of, pol.org_name, first, last, totals, checked.flags, counted, timed, bdays,
        blk.summarize("All blocks", bdays, pol), blk.summaries_by(bdays, pol, "owner"),
        blk.summaries_by(bdays, pol, "room"), room_all, rooms, first_all, first_rooms,
        mt.turnovers(timed, pol), ot_all, ot_rooms, mt.cancellations(counted),
        est.accuracy("All cases", est.booked_pairs(samples), pol.within_minutes),
        est.accuracy_by(samples, lambda c: c.surgeon, pol.within_minutes),
        est.accuracy_by(samples, lambda c: c.procedure, pol.within_minutes),
        est.estimate_table(samples, pol), est.backtest(samples, pol))
