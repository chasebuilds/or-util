"""Text, JSON and CSV output."""

from __future__ import annotations

import csv
import io
import json

from or_util import __version__
from or_util.analysis import Analysis
from or_util.blocks import BlockSummary
from or_util.estimate import Accuracy
from or_util.model import Flag
from or_util.quality import LEFT_OUT_RULES, RULES

NOTE = ("Synthetic data only. Flags are for review. Measures are modeled on common "
        "perioperative measures with configurable definitions; this is not an official "
        "standard.")
ESTIMATE_NOTE = ("The better estimate is the median of earlier actual durations for the "
                 "surgeon and procedure (then the service and procedure, then the service). "
                 "It is a simple planning aid, not a validated model.")


def num(x: float | None, nd: int = 1) -> str:
    return "-" if x is None else f"{x:.{nd}f}"


def pct(x: float | None, nd: int = 1) -> str:
    return "-" if x is None else f"{100 * x:.{nd}f}%"


def _r(x: float | None, nd: int = 4) -> float | None:
    return None if x is None else round(x, nd)


def clock(mins: int) -> str:
    return f"{mins // 60:02d}:{mins % 60:02d}"


def table(headers: list[str], rows: list[list[str]], left: int = 1) -> list[str]:
    """Plain-text table; the first `left` columns are left-aligned."""
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h)
              for i, h in enumerate(headers)]

    def fmt(cells: list[str]) -> str:
        return ("  " + "  ".join(c.ljust(w) if i < left else c.rjust(w)
                                 for i, (c, w) in enumerate(zip(cells, widths, strict=True)))
                ).rstrip()

    return [fmt(headers)] + [fmt(r) for r in rows]


ROOM_HEADERS = ["Room", "Room-days", "Cases", "Utilization", "First cases", "On time",
                "Turnover med", "OT days", "OT min"]


def room_rows(an: Analysis) -> list[list[str]]:
    first = {f.key: f for f in an.first_rooms}
    ot = {o.key: o for o in an.overtime_rooms}
    turn = {d.key: d for d in an.turnover.rooms}
    out = []
    for r in [*an.rooms, an.room_all]:
        f = an.first_all if r.key == "All rooms" else first.get(r.key)
        o = an.overtime_all if r.key == "All rooms" else ot.get(r.key)
        t = an.turnover.overall if r.key == "All rooms" else turn.get(r.key)
        out.append([r.key, f"{r.room_days:,}", f"{r.cases:,}", pct(r.utilization),
                    "0" if f is None else f"{f.n:,}", "-" if f is None else pct(f.rate),
                    "-" if t is None else num(t.median),
                    "0" if o is None else f"{o.days_over:,}",
                    "0" if o is None else f"{o.total_minutes:,.0f}"])
    return out


BLOCK_HEADERS = ["Owner", "Block-days", "Counted", "Allocated h", "Used h", "Utilization",
                 "On time", "Late", "Empty unreleased"]


def block_rows(items: list[BlockSummary]) -> list[list[str]]:
    return [[b.key, f"{b.block_days:,}", f"{b.counted_days:,}", num(b.allocated / 60),
             num(b.used / 60), pct(b.utilization), f"{b.on_time:,}", f"{b.late:,}",
             f"{b.unreleased_empty:,}"] for b in items]


ACC_HEADERS = ["", "n", "Booked", "Actual", "Bias", "MAE", "Within"]


def acc_row(a: Accuracy, within: float) -> list[str]:
    del within
    return [a.key, f"{a.n:,}", num(a.mean_booked), num(a.mean_actual), num(a.bias),
            num(a.mae), pct(a.within, 0)]


def _within_label(an: Analysis) -> str:
    return f"{an.policy.within_minutes:g}"


def to_text(an: Analysis, flag_limit: int | None = 12) -> str:
    p, t = an.policy, an.totals
    win = f"{an.first} to {an.last}" if an.first and an.last else "no usable cases"
    L = [f"or-util report: {an.org}",
         f"As of {an.as_of}. Window {win}. Staffed day {clock(p.staffed_start)} to "
         f"{clock(p.staffed_end)}. Times in minutes.", NOTE, "",
         "Summary"]
    c = an.cancel
    rows = [
        ("Cases read / used", f"{t['cases_read']:,} / {t['cases_used']:,}"),
        ("Cases with in-room times", f"{t['cases_timed']:,}"),
        ("Block days", f"{t['block_days']:,} ({an.block_all.counted_days:,} counted)"),
        ("Room utilization (staffed day)", pct(an.room_all.utilization)),
        ("Block utilization", pct(an.block_all.utilization)),
        (f"First-case on-time starts (grace {p.grace_minutes:g} min)",
         f"{pct(an.first_all.rate)} ({an.first_all.on_time:,} of {an.first_all.n:,})"),
        ("Turnover, median", f"{num(an.turnover.overall.median)} min "
                             f"(n {an.turnover.overall.n:,})"),
        ("Overtime past staffed end", f"{an.overtime_all.total_minutes:,.0f} min on "
                                      f"{an.overtime_all.days_over:,} room-days"),
        ("Same-day cancellation rate", f"{pct(c.rate)} ({c.same_day:,} of {c.booked:,})"),
        (f"Booked duration within {_within_label(an)} min", pct(an.accuracy_all.within, 0)),
        ("Data-quality flags", f"{t['flags']:,} ({t['errors']:,} error, {t['warnings']:,} "
                               "warning)"),
    ]
    w = max(len(k) for k, _ in rows)
    L += [f"  {k.ljust(w)}  {v}" for k, v in rows]
    L += ["", "Rooms (utilization = in-room minutes inside the staffed day / staffed minutes; "
          "OT = overtime)"]
    L += table(ROOM_HEADERS, room_rows(an))
    L += ["", f"Blocks by owner (turnover credit {p.turnover_credit:g} min; time released on "
          f"time {'counted' if p.count_released else 'not counted'} in utilization, "
          "late releases counted)"]
    L += table(BLOCK_HEADERS, block_rows([*an.block_owners, an.block_all]))
    bk = an.block_all
    L += [f"  Released on time {bk.on_time}, released late {bk.late}, unreleased {bk.unreleased} "
          f"({bk.unreleased_empty} of them empty), no owner {bk.unowned}."]
    tn = an.turnover
    L += ["", f"Turnover: {tn.overall.n:,} gaps, mean {num(tn.overall.mean)}, median "
          f"{num(tn.overall.median)}, 90th percentile {num(tn.overall.p90)} min. "
          f"{tn.over_cap} gaps over {p.turnover_cap:g} min left out, {tn.overlaps} overlaps "
          "left out."]
    L += ["", f"Same-day cancellations: {c.same_day:,} of {c.booked:,} booked cases "
          f"({pct(c.rate)}); {c.earlier} cancelled earlier and not counted."]
    L += table(["Reason", "n", "Share"], [[r, str(n), pct(s, 0)] for r, n, s in c.reasons])
    L += ["", f"Duration accuracy (booked vs actual, {p.basis} basis; bias = actual minus "
          f"booked, within = +/-{_within_label(an)} min)"]
    L += table(ACC_HEADERS, [acc_row(an.accuracy_all, p.within_minutes)])
    L += ["", "By surgeon"]
    L += table(ACC_HEADERS, [acc_row(a, p.within_minutes) for a in an.by_surgeon])
    L += ["", "By procedure"]
    L += table(ACC_HEADERS, [acc_row(a, p.within_minutes) for a in an.by_procedure])
    b = an.backtest
    L += ["", f"Better-estimate back-test. {ESTIMATE_NOTE}",
          f"  {b.n:,} cases tested, {b.no_history:,} without enough history."]
    L += table(["", "n", "Bias", "MAE", "Within"],
               [[a.key, f"{a.n:,}", num(a.bias), num(a.mae), pct(a.within, 0)]
                for a in (b.booked, b.model)])
    L += [f"  MAE change: {'-' if b.mae_gain is None else f'{-100 * b.mae_gain:+.1f}%'}. "
          "Basis: " + ", ".join(f"{k} {v:,}" for k, v in b.basis.items()) + "."]
    shown = an.flags if not flag_limit else an.flags[:flag_limit]
    L += ["", f"Flags ({len(an.flags)}; showing {len(shown)})"]
    L += flags_text(shown).rstrip("\n").split("\n") if shown else ["  none"]
    return "\n".join(L).rstrip("\n") + "\n"


def flag_dict(f: Flag) -> dict[str, object]:
    return {"id": f.id, "rule": f.rule, "title": RULES[f.rule][0], "severity": f.severity,
            "source": f.source, "line": f.row, "subject": f.subject, "message": f.message}


def flags_text(flags: list[Flag]) -> str:
    if not flags:
        return "No flags.\n"
    rows = [[f.id, f.severity, RULES[f.rule][0], f"{f.source}:{f.row}", f.subject, f.message]
            for f in flags]
    lines = table(["ID", "Severity", "Flag", "Line", "Subject", "Detail"], rows, left=6)
    return "\n".join(lines) + "\n"


def _csv(headers: list[str], rows: list[list[object]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(headers)
    w.writerows(rows)
    return buf.getvalue()


def room_summary_csv(an: Analysis) -> str:
    first = {f.key: f for f in an.first_rooms}
    ot = {o.key: o for o in an.overtime_rooms}
    turn = {d.key: d for d in an.turnover.rooms}
    rows = []
    for r in an.rooms:
        f, o, t = first.get(r.key), ot.get(r.key), turn.get(r.key)
        rows.append([r.key, r.room_days, r.cases, _r(r.staffed_minutes, 1),
                     _r(r.used_minutes, 1), _r(r.utilization), f.n if f else 0,
                     f.on_time if f else 0, _r(f.rate) if f else None, t.n if t else 0,
                     _r(t.mean, 2) if t else None, _r(t.median, 2) if t else None,
                     o.days_over if o else 0, _r(o.total_minutes, 1) if o else 0])
    return _csv(["room", "room_days", "cases", "staffed_minutes", "used_minutes",
                 "utilization", "first_cases", "first_on_time", "first_on_time_rate",
                 "turnovers", "turnover_mean", "turnover_median", "overtime_days",
                 "overtime_minutes"], rows)


def owner_summary_csv(an: Analysis) -> str:
    rows = [[b.key, b.block_days, b.counted_days, _r(b.allocated, 1), _r(b.used, 1),
             _r(b.utilization), _r(b.other_minutes, 1), b.on_time, b.late, b.released_other,
             b.unreleased, b.unreleased_empty, b.unowned] for b in an.block_owners]
    return _csv(["owner", "block_days", "counted_days", "allocated_minutes", "used_minutes",
                 "utilization", "other_owner_minutes", "released_on_time", "released_late",
                 "released_other", "unreleased", "unreleased_empty", "no_owner"], rows)


def block_days_csv(an: Analysis) -> str:
    rows = [[d.room, d.day, f"{d.start:%H:%M}", f"{d.end:%H:%M}", d.owner, d.status,
             d.released or "", d.cases, _r(d.allocated, 1), _r(d.in_block, 1),
             _r(d.credit, 1), _r(d.used, 1),
             _r(d.used / d.allocated if d.allocated else None), _r(d.other, 1)]
            for d in an.block_days]
    return _csv(["room", "date", "start", "end", "owner", "status", "released_date", "cases",
                 "allocated_minutes", "in_block_minutes", "credit_minutes", "used_minutes",
                 "utilization", "other_owner_minutes"], rows)


def accuracy_csv(an: Analysis) -> str:
    rows = [[kind, a.key, a.n, _r(a.mean_booked, 2), _r(a.mean_actual, 2), _r(a.bias, 2),
             _r(a.mae, 2), _r(a.within)]
            for kind, items in (("surgeon", an.by_surgeon), ("procedure", an.by_procedure))
            for a in items]
    return _csv(["kind", "key", "n", "mean_booked", "mean_actual", "bias", "mae", "within"],
                rows)


def estimates_csv(an: Analysis) -> str:
    rows = [[e.surgeon, e.procedure, e.service, e.n, _r(e.median, 1), _r(e.mean_booked, 1),
             _r(e.gap, 1)] for e in an.estimates]
    return _csv(["surgeon", "procedure", "service", "n", "estimate_minutes",
                 "mean_booked_minutes", "estimate_minus_booked"], rows)


def cancellations_csv(an: Analysis) -> str:
    c = an.cancel
    rows: list[list[object]] = [["reason", r, n, _r(s)] for r, n, s in c.reasons]
    rows += [["service", s, b, _r(rate)] for s, _, b, rate in c.services]
    return _csv(["kind", "key", "cancelled", "share_or_rate"], rows)


def flags_csv(flags: list[Flag]) -> str:
    return _csv(["id", "rule", "severity", "flag", "file", "line", "subject", "message"],
                [[f.id, f.rule, f.severity, RULES[f.rule][0], f.source, f.row, f.subject,
                  f.message] for f in flags])


def to_json(an: Analysis) -> str:
    p, t, c, b = an.policy, an.totals, an.cancel, an.backtest

    def acc(a: Accuracy) -> dict[str, object]:
        return {"key": a.key, "n": a.n, "mean_booked": _r(a.mean_booked, 2),
                "mean_actual": _r(a.mean_actual, 2), "bias": _r(a.bias, 2),
                "mae": _r(a.mae, 2), "within": _r(a.within)}

    def summ(s: BlockSummary) -> dict[str, object]:
        return {"key": s.key, "block_days": s.block_days, "counted_days": s.counted_days,
                "allocated_minutes": _r(s.allocated, 1), "used_minutes": _r(s.used, 1),
                "utilization": _r(s.utilization), "other_owner_minutes": _r(s.other_minutes, 1),
                "released_on_time": s.on_time, "released_late": s.late,
                "released_other": s.released_other, "unreleased": s.unreleased,
                "unreleased_empty": s.unreleased_empty, "no_owner": s.unowned}

    doc = {
        "tool": f"or-util {__version__}", "org": an.org, "as_of": str(an.as_of),
        "window": {"first": str(an.first) if an.first else None,
                   "last": str(an.last) if an.last else None},
        "note": NOTE,
        "policy": {"staffed_start": clock(p.staffed_start), "staffed_end": clock(p.staffed_end),
                   "turnover_credit_minutes": p.turnover_credit,
                   "count_released_time": p.count_released, "grace_minutes": p.grace_minutes,
                   "turnover_cap_minutes": p.turnover_cap, "basis": p.basis,
                   "within_minutes": p.within_minutes, "min_history": p.min_history},
        "totals": t,
        "rooms": [{"room": r.key, "room_days": r.room_days, "cases": r.cases,
                   "staffed_minutes": _r(r.staffed_minutes, 1),
                   "used_minutes": _r(r.used_minutes, 1), "utilization": _r(r.utilization)}
                  for r in [*an.rooms, an.room_all]],
        "blocks": {"overall": summ(an.block_all), "by_owner": [summ(s) for s in an.block_owners],
                   "by_room": [summ(s) for s in an.block_rooms]},
        "first_case": [{"room": f.key, "n": f.n, "on_time": f.on_time, "rate": _r(f.rate),
                        "mean_minutes_late": _r(f.mean_late, 1)}
                       for f in [*an.first_rooms, an.first_all]],
        "turnover": {"overall": {"n": an.turnover.overall.n,
                                 "mean": _r(an.turnover.overall.mean, 2),
                                 "median": _r(an.turnover.overall.median, 2),
                                 "p90": _r(an.turnover.overall.p90, 2)},
                     "by_room": [{"room": d.key, "n": d.n, "mean": _r(d.mean, 2),
                                  "median": _r(d.median, 2), "p90": _r(d.p90, 2)}
                                 for d in an.turnover.rooms],
                     "over_cap": an.turnover.over_cap, "overlaps": an.turnover.overlaps},
        "overtime": [{"room": o.key, "room_days": o.room_days, "days_over": o.days_over,
                      "total_minutes": _r(o.total_minutes, 1),
                      "mean_per_room_day": _r(o.mean_per_day, 2),
                      "max_minutes": _r(o.max_minutes, 1)}
                     for o in [*an.overtime_rooms, an.overtime_all]],
        "cancellations": {"booked": c.booked, "same_day": c.same_day, "earlier": c.earlier,
                          "rate": _r(c.rate),
                          "reasons": [{"reason": r, "n": n, "share": _r(s)}
                                      for r, n, s in c.reasons],
                          "by_service": [{"service": s, "booked": a, "cancelled": n,
                                          "rate": _r(r)} for s, a, n, r in c.services]},
        "accuracy": {"overall": acc(an.accuracy_all),
                     "by_surgeon": [acc(a) for a in an.by_surgeon],
                     "by_procedure": [acc(a) for a in an.by_procedure]},
        "estimates": [{"surgeon": e.surgeon, "procedure": e.procedure, "service": e.service,
                       "n": e.n, "estimate_minutes": _r(e.median, 1),
                       "mean_booked_minutes": _r(e.mean_booked, 1)} for e in an.estimates],
        "backtest": {"note": ESTIMATE_NOTE, "n": b.n, "no_history": b.no_history,
                     "booked": acc(b.booked), "better_estimate": acc(b.model),
                     "mae_gain": _r(b.mae_gain), "basis": b.basis},
        "rules": {r: {"title": title, "severity": sev, "left_out": r in LEFT_OUT_RULES,
                      "flags": sum(f.rule == r for f in an.flags)}
                  for r, (title, sev) in RULES.items()},
        "flags": [flag_dict(f) for f in an.flags],
    }
    return json.dumps(doc, indent=2) + "\n"


def case_rows_csv(an: Analysis, all_cases: list) -> str:
    """One row per case read, with the derived duration measures and the rules that fired."""
    from or_util.timing import actual_minutes, booked_minutes, interval

    kept = {c.row for c in an.cases}
    timed = {c.row for c in an.timed}
    fired: dict[int, list[str]] = {}
    for f in an.flags:
        if f.source == "cases":
            fired.setdefault(f.row, []).append(f.rule)
    rows = []
    for c in all_cases:
        status = ("left out" if c.row not in kept else "cancelled" if c.cancelled
                  else "counted" if c.row in timed and interval(c) else "no timing")
        a = actual_minutes(c, an.policy.basis) if c.row in timed else None
        b = booked_minutes(c)
        rows.append([c.row, c.case_id, c.day or "", c.room, c.surgeon, c.service, c.procedure,
                     c.case_type, status, _r(b, 1), _r(a, 1),
                     _r(a - b, 1) if a is not None and b is not None else None,
                     " ".join(fired.get(c.row, []))])
    return _csv(["line", "case_id", "date", "room", "surgeon", "service", "procedure",
                 "case_type", "status", "booked_minutes", "actual_minutes", "error_minutes",
                 "rules"], rows)
