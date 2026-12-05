"""Read the input folder: cases.csv, optional blocks.csv and policy.toml."""

from __future__ import annotations

import csv
import re
import tomllib
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

from or_util.model import BASES, WEEKDAYS, Block, Case, Dataset, Policy

CASES_FILE = "cases.csv"
BLOCKS_FILE = "blocks.csv"
POLICY_FILE = "policy.toml"
CASE_REQUIRED = ("case_id", "date", "room")
CASE_KNOWN = ("case_id", "date", "room", "surgeon", "service", "procedure", "case_type",
              "scheduled_start", "scheduled_end", "booked_minutes", "in_room", "incision",
              "close", "out_of_room", "cancelled", "cancel_reason", "cancel_date",
              "anesthesia_type")
CASE_ALIASES = {
    "id": "case_id", "case": "case_id", "case_number": "case_id", "or_date": "date",
    "surgery_date": "date", "service_date": "date", "or_room": "room", "location": "room",
    "attending": "surgeon", "surgeon_id": "surgeon", "service_line": "service",
    "specialty": "service", "proc": "procedure", "procedure_name": "procedure",
    "type": "case_type", "case_class": "case_type", "class": "case_type",
    "sched_start": "scheduled_start", "scheduled_start_time": "scheduled_start",
    "sched_end": "scheduled_end", "scheduled_end_time": "scheduled_end",
    "booked_duration": "booked_minutes", "booked_min": "booked_minutes",
    "scheduled_minutes": "booked_minutes", "scheduled_duration": "booked_minutes",
    "in_room_time": "in_room", "wheels_in": "in_room", "patient_in_room": "in_room",
    "incision_time": "incision", "procedure_start": "incision", "close_time": "close",
    "procedure_end": "close", "out_of_room_time": "out_of_room", "out_room": "out_of_room",
    "wheels_out": "out_of_room", "patient_out_of_room": "out_of_room",
    "cancel": "cancelled", "cancel_flag": "cancelled", "canceled": "cancelled",
    "cancellation_reason": "cancel_reason", "reason": "cancel_reason",
    "canceled_date": "cancel_date", "cancellation_date": "cancel_date",
    "anesthesia": "anesthesia_type",
}
TIME_COLUMNS = ("scheduled_start", "scheduled_end", "in_room", "incision", "close",
                "out_of_room")
BLOCK_REQUIRED = ("room", "start", "end")
BLOCK_KNOWN = ("room", "date", "weekday", "start", "end", "owner", "release_days",
               "released_date")
BLOCK_ALIASES = {
    "or_room": "room", "day": "weekday", "day_of_week": "weekday", "block_date": "date",
    "start_time": "start", "end_time": "end", "owner_service": "owner",
    "owner_surgeon": "owner", "block_owner": "owner", "service": "owner",
    "release_deadline_days": "release_days", "release_deadline": "release_days",
    "release_days_before": "release_days", "released": "released_date",
    "released_on": "released_date",
}
TYPE_WORDS = {
    "elective": "elective", "scheduled": "elective", "add_on": "add-on", "addon": "add-on",
    "add": "add-on", "emergency": "emergency", "emergent": "emergency", "emerg": "emergency",
    "stat": "emergency",
}
YES = {"y", "yes", "true", "1", "x", "cancelled", "canceled"}
NO = {"", "n", "no", "false", "0"}
TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ](\d{1,2}):(\d{2})(?::\d{2})?$")
CLOCK_RE = re.compile(r"^(\d{1,2}):(\d{2})(?::\d{2})?$")

POLICY_KEYS = {
    "": {"org_name", "as_of"},
    "day": {"staffed_start", "staffed_end", "staffed_days"},
    "blocks": {"turnover_credit_minutes", "count_released_time"},
    "starts": {"grace_minutes"},
    "turnover": {"cap_minutes"},
    "overtime": {"include_emergency"},
    "estimate": {"basis", "within_minutes", "min_history"},
    "flags": {"min_case_minutes", "max_case_minutes", "outlier_ratio", "outlier_min_n"},
}


class InputError(ValueError):
    """Bad or inconsistent input; the message names the file and line."""


def normalize_header(raw: str, aliases: dict[str, str]) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", (raw or "").strip().lower()).strip("_")
    return aliases.get(key, key)


def clean(value: object) -> str:
    return " ".join(str(value or "").split())


def parse_date(raw: str | None) -> date | None:
    """YYYY-MM-DD. Blank gives None; anything else raises ValueError."""
    text = (raw or "").strip()
    if not text:
        return None
    if len(text) != 10:
        raise ValueError(f"not a date: {text!r}")
    return date.fromisoformat(text)


def parse_clock(raw: str | None) -> int | None:
    """HH:MM as minutes after midnight (00:00 to 23:59). Blank gives None."""
    text = (raw or "").strip()
    if not text:
        return None
    m = CLOCK_RE.match(text)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError(f"not a clock time: {text!r}")
    return int(m.group(1)) * 60 + int(m.group(2))


def parse_time(raw: str | None, day: date | None) -> datetime | None:
    """`YYYY-MM-DD HH:MM[:SS]` (a T also works), or `HH:MM` on the case date. Blank is None."""
    text = (raw or "").strip()
    if not text:
        return None
    m = TS_RE.match(text)
    if m:
        h, mi = int(m.group(2)), int(m.group(3))
        if h > 23 or mi > 59:
            raise ValueError(f"not a time: {text!r}")
        return datetime.fromisoformat(m.group(1)) + timedelta(hours=h, minutes=mi)
    if CLOCK_RE.match(text):
        if day is None:
            raise ValueError("clock time but no usable date")
        mins = parse_clock(text)
        assert mins is not None
        return datetime.combine(day, datetime.min.time()) + timedelta(minutes=mins)
    raise ValueError(f"not a time: {text!r}")


def parse_case_type(raw: str | None) -> tuple[str, bool]:
    """(type, recognized). Blank means elective and is recognized; unknown is elective, not."""
    text = (raw or "").strip()
    if not text:
        return "elective", True
    key = re.sub(r"[^a-z]+", "_", text.lower()).strip("_")
    if key in TYPE_WORDS:
        return TYPE_WORDS[key], True
    return "elective", False


def parse_bool(raw: str | None) -> bool:
    key = (raw or "").strip().lower()
    if key in YES:
        return True
    if key in NO:
        return False
    raise ValueError(f"not a yes/no value: {raw!r}")


def parse_positive(raw: str | None) -> float | None:
    text = (raw or "").strip()
    if not text:
        return None
    value = float(text)
    if not value > 0 or value != value or value == float("inf"):
        raise ValueError(f"not a positive number: {text!r}")
    return value


def parse_weekday(raw: str | None) -> int | None:
    key = (raw or "").strip().lower()[:3]
    if not key:
        return None
    for i, name in enumerate(WEEKDAYS):
        if name.lower() == key:
            return i
    raise ValueError(f"not a weekday: {raw!r}")


def _read(path: Path, known: tuple[str, ...], aliases: dict[str, str],
          required: tuple[str, ...]):
    """Yield (lineno, record) after checking the header."""
    if not path.is_file():
        raise InputError(f"{path.name}: file not found")
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if header is None:
            raise InputError(f"{path.name}: file is empty")
        names = [normalize_header(h, aliases) for h in header]
        seen: set[str] = set()
        for n in names:
            if n in seen and n in known:
                raise InputError(f"{path.name}: column {n!r} appears twice (after aliases)")
            seen.add(n)
        missing = [c for c in required if c not in seen]
        if missing:
            raise InputError(f"{path.name}: missing required column(s): {', '.join(missing)}")
        for lineno, cells in enumerate(reader, start=2):
            if any(c.strip() for c in cells):
                yield lineno, dict(zip(names, cells, strict=False))


def load_cases(path: str | Path) -> list[Case]:
    path = Path(path)
    cases = []
    for lineno, rec in _read(path, CASE_KNOWN, CASE_ALIASES, CASE_REQUIRED):
        case_id = clean(rec.get("case_id"))
        if not case_id:
            raise InputError(f"{path.name} line {lineno}: blank case_id")
        bad: list[str] = []
        day: date | None = None
        try:
            day = parse_date(rec.get("date"))
            if day is None:
                bad.append("date")
        except ValueError:
            bad.append("date")
        times: dict[str, datetime | None] = {}
        for col in TIME_COLUMNS:
            try:
                times[col] = parse_time(rec.get(col), day)
            except ValueError:
                times[col] = None
                bad.append(col)
        ctype, known = parse_case_type(rec.get("case_type"))
        try:
            booked = parse_positive(rec.get("booked_minutes"))
        except ValueError:
            booked = None
            bad.append("booked_minutes")
        try:
            cancelled = parse_bool(rec.get("cancelled"))
        except ValueError:
            cancelled = False
            bad.append("cancelled")
        try:
            cancel_date = parse_date(rec.get("cancel_date"))
        except ValueError:
            cancel_date = None
            bad.append("cancel_date")
        cases.append(Case(
            row=lineno, case_id=case_id, day=day, room=clean(rec.get("room")).upper(),
            surgeon=clean(rec.get("surgeon")).upper(), service=clean(rec.get("service")),
            procedure=clean(rec.get("procedure")), sched_start=times["scheduled_start"],
            sched_end=times["scheduled_end"], in_room=times["in_room"],
            incision=times["incision"], close=times["close"], out_room=times["out_of_room"],
            case_type=ctype, type_known=known, booked=booked, cancelled=cancelled,
            cancel_reason=clean(rec.get("cancel_reason")), cancel_date=cancel_date,
            anesthesia=clean(rec.get("anesthesia_type")), bad=tuple(bad)))
    return cases


def load_blocks(path: str | Path) -> list[Block]:
    path = Path(path)
    blocks = []
    rows = _read(path, BLOCK_KNOWN, BLOCK_ALIASES, BLOCK_REQUIRED)
    for lineno, rec in rows:
        if "date" not in rec and "weekday" not in rec:
            raise InputError(f"{path.name}: needs a date or weekday column")
        room = clean(rec.get("room")).upper()
        if not room:
            raise InputError(f"{path.name} line {lineno}: blank room")
        bad: list[str] = []
        parsed: dict[str, object] = {}
        for col, fn in (("date", parse_date), ("weekday", parse_weekday),
                        ("start", parse_clock), ("end", parse_clock),
                        ("released_date", parse_date)):
            try:
                parsed[col] = fn(rec.get(col))
            except ValueError:
                parsed[col] = None
                bad.append(col)
        if parsed["date"] is None and parsed["weekday"] is None and not (
                {"date", "weekday"} & set(bad)):
            bad.append("date")
        for col in ("start", "end"):
            if parsed[col] is None and col not in bad:
                bad.append(col)
        if (isinstance(parsed["start"], int) and isinstance(parsed["end"], int)
                and parsed["end"] <= parsed["start"] and "end" not in bad):
            bad.append("end")
        release: int | None = None
        raw_release = (rec.get("release_days") or "").strip()
        if raw_release:
            try:
                release = int(raw_release)
                if release < 0:
                    raise ValueError
            except ValueError:
                release = None
                bad.append("release_days")
        day, weekday = parsed["date"], parsed["weekday"]
        blocks.append(Block(
            row=lineno, room=room, day=day if isinstance(day, date) else None,
            weekday=weekday if isinstance(weekday, int) else None,
            start=parsed["start"] if isinstance(parsed["start"], int) else None,
            end=parsed["end"] if isinstance(parsed["end"], int) else None,
            owner=clean(rec.get("owner")), release_days=release,
            released=parsed["released_date"] if isinstance(parsed["released_date"], date)
            else None, bad=tuple(bad)))
    return blocks


def _date_value(raw: object, what: str) -> date:
    if isinstance(raw, datetime):
        raise InputError(f"{what}: expected a date, got a date-time")
    if isinstance(raw, date):
        return raw
    try:
        parsed = parse_date(str(raw))
    except ValueError:
        parsed = None
    if parsed is None:
        raise InputError(f"{what}: {str(raw).strip()!r} is not a date (use YYYY-MM-DD)")
    return parsed


def parse_date_strict(raw: object, what: str) -> date:
    return _date_value(raw, what)


def _clock_value(raw: object, what: str) -> int:
    try:
        mins = parse_clock(str(raw))
    except ValueError:
        mins = None
    if mins is None:
        raise InputError(f"{what}: {str(raw).strip()!r} is not a time (use HH:MM)")
    return mins


def _number(raw: object, what: str, lo: float, hi: float) -> float:
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        raise InputError(f"{what}: expected a number")
    if not lo <= raw <= hi:
        raise InputError(f"{what}: must be between {lo:g} and {hi:g}")
    return float(raw)


def load_policy(path: str | Path | None) -> Policy:
    if path is None or not Path(path).is_file():
        return Policy()
    path = Path(path)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except tomllib.TOMLDecodeError as exc:
        raise InputError(f"{path.name}: {exc}") from exc
    for section, value in raw.items():
        if isinstance(value, dict):
            if section not in POLICY_KEYS or section == "":
                raise InputError(f"{path.name}: unknown section [{section}]")
            extra = set(value) - POLICY_KEYS[section]
            if extra:
                raise InputError(f"{path.name}: unknown key(s) in [{section}]: "
                                 f"{', '.join(sorted(extra))}")
        elif section not in POLICY_KEYS[""]:
            raise InputError(f"{path.name}: unknown key {section!r}")
    day, blocks = raw.get("day", {}), raw.get("blocks", {})
    starts, turn = raw.get("starts", {}), raw.get("turnover", {})
    ot, est, flags = raw.get("overtime", {}), raw.get("estimate", {}), raw.get("flags", {})
    kw: dict[str, object] = {}
    if "org_name" in raw:
        kw["org_name"] = clean(raw["org_name"]) or Policy().org_name
    if "as_of" in raw:
        kw["as_of"] = _date_value(raw["as_of"], "as_of")
    if "staffed_start" in day:
        kw["staffed_start"] = _clock_value(day["staffed_start"], "[day] staffed_start")
    if "staffed_end" in day:
        kw["staffed_end"] = _clock_value(day["staffed_end"], "[day] staffed_end")
    if "staffed_days" in day:
        names = day["staffed_days"]
        if not isinstance(names, list) or not names:
            raise InputError("[day] staffed_days: expected a list such as [\"Mon\", \"Tue\"]")
        try:
            kw["staffed_days"] = tuple(sorted({parse_weekday(str(n)) for n in names}))
        except ValueError as exc:
            raise InputError(f"[day] staffed_days: {exc}") from exc
    if "turnover_credit_minutes" in blocks:
        kw["turnover_credit"] = _number(blocks["turnover_credit_minutes"],
                                        "[blocks] turnover_credit_minutes", 0, 240)
    if "count_released_time" in blocks:
        if not isinstance(blocks["count_released_time"], bool):
            raise InputError("[blocks] count_released_time: expected true or false")
        kw["count_released"] = blocks["count_released_time"]
    if "grace_minutes" in starts:
        kw["grace_minutes"] = _number(starts["grace_minutes"], "[starts] grace_minutes", 0, 120)
    if "cap_minutes" in turn:
        kw["turnover_cap"] = _number(turn["cap_minutes"], "[turnover] cap_minutes", 1, 1440)
    if "include_emergency" in ot:
        if not isinstance(ot["include_emergency"], bool):
            raise InputError("[overtime] include_emergency: expected true or false")
        kw["overtime_emergency"] = ot["include_emergency"]
    if "basis" in est:
        if est["basis"] not in BASES:
            raise InputError(f"[estimate] basis: must be one of {', '.join(BASES)}")
        kw["basis"] = est["basis"]
    if "within_minutes" in est:
        kw["within_minutes"] = _number(est["within_minutes"], "[estimate] within_minutes", 1, 240)
    if "min_history" in est:
        kw["min_history"] = int(_number(est["min_history"], "[estimate] min_history", 1, 1000))
    for key, attr, lo, hi in (("min_case_minutes", "min_case_minutes", 0, 1440),
                              ("max_case_minutes", "max_case_minutes", 1, 2880),
                              ("outlier_ratio", "outlier_ratio", 1.01, 100)):
        if key in flags:
            kw[attr] = _number(flags[key], f"[flags] {key}", lo, hi)
    if "outlier_min_n" in flags:
        kw["outlier_min_n"] = int(_number(flags["outlier_min_n"], "[flags] outlier_min_n", 2,
                                          100000))
    pol = replace(Policy(), **kw)  # type: ignore[arg-type]
    if pol.staffed_end <= pol.staffed_start:
        raise InputError("[day] staffed_end must be after staffed_start")
    if pol.min_case_minutes >= pol.max_case_minutes:
        raise InputError("[flags] min_case_minutes must be below max_case_minutes")
    return pol


def load_dataset(data: str | Path, policy_path: str | Path | None = None,
                 blocks_path: str | Path | None = None) -> Dataset:
    """`data` is a folder holding cases.csv (blocks.csv and policy.toml optional) or a CSV."""
    data = Path(data)
    if data.is_dir():
        cases_file = data / CASES_FILE
        folder = data
    elif data.is_file():
        cases_file, folder = data, data.parent
    else:
        raise InputError(f"{data}: not found")
    cases = load_cases(cases_file)
    blocks_file = Path(blocks_path) if blocks_path else folder / BLOCKS_FILE
    if blocks_path and not blocks_file.is_file():
        raise InputError(f"{blocks_file.name}: file not found")
    blocks = load_blocks(blocks_file) if blocks_file.is_file() else []
    policy_file = Path(policy_path) if policy_path else folder / POLICY_FILE
    if policy_path and not policy_file.is_file():
        raise InputError(f"{policy_file.name}: file not found")
    return Dataset(cases, blocks, load_policy(policy_file))
