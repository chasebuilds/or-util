"""Command line: or-util report | flags | cases | blocks | estimates | demo."""

from __future__ import annotations

import json
import sys
from argparse import ArgumentParser, Namespace
from dataclasses import replace
from datetime import date
from pathlib import Path

from or_util import __version__
from or_util.analysis import Analysis, analyze
from or_util.demo import SEED, write_demo
from or_util.html_report import to_html
from or_util.loader import InputError, load_dataset, parse_date_strict
from or_util.model import BASES, Dataset
from or_util.quality import RULES
from or_util.reports import (
    accuracy_csv,
    block_days_csv,
    cancellations_csv,
    case_rows_csv,
    estimates_csv,
    flag_dict,
    flags_csv,
    flags_text,
    num,
    owner_summary_csv,
    pct,
    room_summary_csv,
    table,
    to_json,
    to_text,
)


def _write(text: str, out: str | None) -> None:
    if out:
        Path(out).write_bytes(text.encode("utf-8"))
    else:
        sys.stdout.write(text)


def _load(args: Namespace) -> tuple[Dataset, Analysis]:
    ds = load_dataset(args.data_dir, args.policy, args.blocks)
    pol = ds.policy
    for opt, field, lo, hi in (("grace", "grace_minutes", 0, 120),
                               ("turnover_credit", "turnover_credit", 0, 240),
                               ("turnover_cap", "turnover_cap", 1, 1440)):
        val = getattr(args, opt, None)
        if val is not None:
            if not lo <= val <= hi:
                raise InputError(f"--{opt.replace('_', '-')} must be between {lo} and {hi}")
            pol = replace(pol, **{field: float(val)})
    if getattr(args, "basis", None):
        pol = replace(pol, basis=args.basis)
    as_of = parse_date_strict(args.as_of, "--as-of") if args.as_of else None
    ds = replace(ds, policy=pol)
    return ds, analyze(ds, as_of or pol.as_of or date.today())


def _analysis(args: Namespace) -> Analysis:
    return _load(args)[1]


def cmd_report(args: Namespace) -> int:
    an = _analysis(args)
    text = {
        "json": lambda: to_json(an),
        "csv": lambda: room_summary_csv(an),
        "html": lambda: to_html(an),
        "text": lambda: to_text(an, args.limit or None),
    }[args.format]()
    _write(text, args.out)
    return 0


def cmd_flags(args: Namespace) -> int:
    an = _analysis(args)
    flags = [f for f in an.flags if not args.rule or f.rule == args.rule.upper()]
    if args.format == "csv":
        text = flags_csv(flags)
    elif args.format == "json":
        text = json.dumps([flag_dict(f) for f in flags], indent=2) + "\n"
    else:
        text = flags_text(flags)
    _write(text, args.out)
    return 0


def cmd_cases(args: Namespace) -> int:
    ds, an = _load(args)
    _write(case_rows_csv(an, ds.cases), args.out)
    return 0


def cmd_blocks(args: Namespace) -> int:
    an = _analysis(args)
    if args.by_day:
        _write(block_days_csv(an), args.out)
    else:
        _write(owner_summary_csv(an), args.out)
    return 0


def estimates_text(an: Analysis) -> str:
    b = an.backtest
    lines = [f"Better estimate, back-tested on {b.n:,} cases "
             f"({b.no_history:,} without enough history).",
             f"  Booked: MAE {num(b.booked.mae)} min, within {pct(b.booked.within, 0)}. "
             f"Better estimate: MAE {num(b.model.mae)} min, within {pct(b.model.within, 0)}.",
             ""]
    rows = [[e.surgeon, e.procedure, str(e.n), num(e.median, 0), num(e.mean_booked, 0),
             num(e.gap, 0)] for e in an.estimates]
    lines += table(["Surgeon", "Procedure", "n", "Estimate", "Booked", "Gap"], rows, left=2)
    return "\n".join(lines) + "\n"


def cmd_estimates(args: Namespace) -> int:
    an = _analysis(args)
    _write(estimates_csv(an) if args.format == "csv" else estimates_text(an), args.out)
    return 0


def write_outputs(data_dir: Path, out_dir: Path) -> list[Path]:
    """Analyze data_dir and write every report format into out_dir."""
    ds = load_dataset(data_dir)
    an = analyze(ds, ds.policy.as_of or date.today())
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "report.txt": to_text(an),
        "report.json": to_json(an),
        "room_summary.csv": room_summary_csv(an),
        "owner_summary.csv": owner_summary_csv(an),
        "block_days.csv": block_days_csv(an),
        "accuracy.csv": accuracy_csv(an),
        "estimates.csv": estimates_csv(an),
        "cancellations.csv": cancellations_csv(an),
        "flags.csv": flags_csv(an.flags),
        "cases_out.csv": case_rows_csv(an, ds.cases),
        "report.html": to_html(an),
    }
    paths = []
    for name, text in files.items():
        p = out_dir / name
        p.write_bytes(text.encode("utf-8"))
        paths.append(p)
    return paths


def cmd_demo(args: Namespace) -> int:
    out = Path(args.out_dir)
    if out.exists() and any(out.iterdir()) and not args.force:
        print(f"error: {out.name} is not empty (use --force to overwrite)", file=sys.stderr)
        return 2
    inputs = write_demo(out, args.seed)
    outputs = write_outputs(out, out / "out")
    print(f"Wrote {len(inputs)} input files and {len(outputs)} reports of synthetic data "
          f"(no real patients). Try: or-util report {args.out_dir}")
    return 0


def build_parser() -> ArgumentParser:
    p = ArgumentParser(
        prog="or-util",
        description="Operating room analytics from synthetic case data: block and room "
                    "utilization, first-case starts, turnover, overtime, same-day cancellations, "
                    "case-duration estimate accuracy and data-quality flags. Measures are "
                    "modeled on common perioperative measures; not an official standard.",
    )
    p.add_argument("--version", action="version", version=f"or-util {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def data_args(sp: ArgumentParser, tuning: bool = False) -> None:
        sp.add_argument("data_dir", help="folder with cases.csv (blocks.csv and policy.toml "
                        "optional), or a cases CSV file")
        sp.add_argument("--policy", help="policy TOML (default: DATA_DIR/policy.toml)")
        sp.add_argument("--blocks", help="block schedule CSV (default: DATA_DIR/blocks.csv)")
        sp.add_argument("--as-of", help="as-of date YYYY-MM-DD for the future-date check "
                        "(default: policy as_of, else today)")
        sp.add_argument("-o", "--out", help="write to this file instead of stdout")
        if tuning:
            sp.add_argument("--grace", type=float, help="first-case grace minutes")
            sp.add_argument("--turnover-credit", dest="turnover_credit", type=float,
                            help="block turnover credit minutes")
            sp.add_argument("--turnover-cap", dest="turnover_cap", type=float,
                            help="leave out turnover gaps over this many minutes")
            sp.add_argument("--basis", choices=BASES, help="duration basis")

    r = sub.add_parser("report", help="every measure and the flags")
    data_args(r, tuning=True)
    r.add_argument("--format", choices=("text", "json", "csv", "html"), default="text")
    r.add_argument("--limit", type=int, default=12,
                   help="text format: list at most N flags (default 12, 0 = all)")
    r.set_defaults(func=cmd_report)

    f = sub.add_parser("flags", help="data-quality flags only")
    data_args(f)
    f.add_argument("--format", choices=("text", "csv", "json"), default="text")
    f.add_argument("--rule", help=f"only this rule ({', '.join(RULES)})")
    f.set_defaults(func=cmd_flags)

    c = sub.add_parser("cases", help="one CSV row per case with status and error")
    data_args(c, tuning=True)
    c.set_defaults(func=cmd_cases)

    b = sub.add_parser("blocks", help="block utilization by owner (or --by-day)")
    data_args(b, tuning=True)
    b.add_argument("--by-day", action="store_true", help="one row per block day")
    b.set_defaults(func=cmd_blocks)

    e = sub.add_parser("estimates", help="the better duration estimate per surgeon and "
                       "procedure, with the back-test")
    data_args(e, tuning=True)
    e.add_argument("--format", choices=("text", "csv"), default="text")
    e.set_defaults(func=cmd_estimates)

    d = sub.add_parser("demo", help="write the synthetic dataset and every report")
    d.add_argument("out_dir")
    d.add_argument("--seed", type=int, default=SEED)
    d.add_argument("--force", action="store_true", help="write into a non-empty folder")
    d.set_defaults(func=cmd_demo)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
