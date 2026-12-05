"""The generator is seeded, deterministic, and matches the committed examples byte for byte."""

import csv
import io
import random
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from or_util.analysis import analyze
from or_util.cli import write_outputs
from or_util.demo import (
    AS_OF,
    BLOCK_COLUMNS,
    BLOCKS,
    CASE_COLUMNS,
    END,
    FUTURE_DAYS,
    ONCALL,
    PLANTED,
    POLICY_TOML,
    SEED,
    START,
    SURGEONS,
    blocks_csv,
    cases_csv,
    generate,
    generate_all,
    generate_blocks,
    write_demo,
)
from or_util.loader import load_dataset
from or_util.quality import RULES

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ["report.txt", "report.json", "room_summary.csv", "owner_summary.csv", "block_days.csv",
           "accuracy.csv", "estimates.csv", "cancellations.csv", "flags.csv", "cases_out.csv",
           "report.html"]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo") / "demo"
    write_demo(d)
    write_outputs(d, d / "out")
    return d


@pytest.fixture(scope="module")
def an(demo):
    ds = load_dataset(demo)
    return analyze(ds, ds.policy.as_of)


@pytest.fixture(scope="module")
def rows():
    return generate(SEED)


def test_generate_is_deterministic(rows):
    assert generate(SEED) == rows
    assert cases_csv(generate(SEED)) == cases_csv(rows)
    assert blocks_csv(generate_blocks(SEED)) == blocks_csv(generate_blocks(SEED))


def test_other_seed_gives_other_data(rows):
    assert cases_csv(generate(SEED + 1)) != cases_csv(rows)


def test_default_seed_value():
    assert SEED == 20261215


def test_generate_does_not_touch_global_random():
    random.seed(5)
    before = random.random()
    random.seed(5)
    generate(SEED)
    assert random.random() == before


@pytest.mark.parametrize("name", ["cases.csv", "blocks.csv", "policy.toml"])
def test_inputs_match_committed(demo, name):
    assert (demo / name).read_bytes() == (ROOT / "examples" / "demo" / name).read_bytes()


@pytest.mark.parametrize("name", OUTPUTS)
def test_outputs_match_committed(demo, name):
    assert (demo / "out" / name).read_bytes() == (
        ROOT / "examples" / "demo" / "out" / name).read_bytes()


def test_html_example_matches(demo):
    assert (demo / "out" / "report.html").read_bytes() == (
        ROOT / "docs" / "example-report.html").read_bytes()


def test_policy_text_matches_constant():
    assert (ROOT / "examples" / "demo" / "policy.toml").read_text(encoding="utf-8") == POLICY_TOML


def test_policy_file_loads_and_matches_defaults_except_org(demo):
    from or_util.model import Policy

    ds = load_dataset(demo)
    assert ds.policy == Policy(as_of=AS_OF)


def test_csv_headers_and_size(rows):
    text = cases_csv(rows)
    assert text.splitlines()[0] == ",".join(CASE_COLUMNS)
    assert 900 < len(rows) < 2000 and "\r" not in text
    assert blocks_csv(generate_blocks()).splitlines()[0] == ",".join(BLOCK_COLUMNS)


def test_csv_parses_back_to_rows(rows):
    assert list(csv.DictReader(io.StringIO(cases_csv(rows)))) == rows


def test_window_constants():
    assert START.weekday() == 0 and AS_OF >= END and (END - START).days == 70
    assert all(d > AS_OF for d in FUTURE_DAYS)


@pytest.mark.parametrize("rule,n", sorted(PLANTED.items()))
def test_each_rule_fires_exactly_the_planted_number_of_times(an, rule, n):
    assert sum(f.rule == rule for f in an.flags) == n


def test_every_rule_is_planted_and_fires(an):
    assert set(PLANTED) == set(RULES) and {f.rule for f in an.flags} == set(RULES)


def test_no_flags_beyond_the_planted_ones(an):
    assert len(an.flags) == sum(PLANTED.values())


def test_case_ids_look_synthetic(rows):
    assert all(re.fullmatch(r"C\d{6}", r["case_id"]) for r in rows)


def test_no_patient_columns(rows):
    forbidden = {"name", "dob", "ssn", "mrn", "patient", "address", "phone", "email", "zip"}
    assert not forbidden & {c.lower() for c in rows[0]}


def test_surgeons_are_fictional_codes(rows):
    assert {r["surgeon"] for r in rows} <= set(SURGEONS) | set(ONCALL)
    assert all(re.fullmatch(r"S\d{2}", s) for s in SURGEONS)


def test_rooms_and_case_types(rows):
    assert {r["room"] for r in rows} == {"OR1", "OR2", "OR3", "OR4", "OR5", "OR6"}
    assert {r["case_type"] for r in rows} >= {"elective", "add-on", "emergency"}


def test_every_case_row_has_the_columns(rows):
    assert all(set(r) == set(CASE_COLUMNS) for r in rows)


def test_dates_inside_window_except_planted_future(rows):
    out = 0
    for r in rows:
        try:
            d = date.fromisoformat(r["date"])
        except ValueError:
            continue
        out += not START <= d < END
    assert out == PLANTED["OR010"]


def test_time_values_are_full_timestamps_or_blank_or_planted_bad(rows):
    ok = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")
    bad = [r[c] for r in rows for c in ("in_room", "out_of_room", "incision", "close")
           if r[c] and not ok.fullmatch(r[c])]
    assert sorted(bad) == ["25:99", "TBD"]


def test_blocks_cover_rooms_and_weekdays():
    blocks = generate_blocks()
    weekday = [b for b in blocks if b["weekday"]]
    assert len(weekday) == sum(len(b[1]) for b in BLOCKS)
    assert {b["weekday"] for b in weekday} == {"Mon", "Tue", "Wed", "Thu", "Fri"}
    assert {b["room"] for b in blocks} == {"OR1", "OR2", "OR3", "OR4", "OR5"}


def test_blocks_have_owners_released_dates_and_two_unowned():
    blocks = generate_blocks()
    assert sum(not b["owner"] for b in blocks) == PLANTED["OR007"]
    released = [b for b in blocks if b["released_date"]]
    assert len(released) > 20 and all(b["date"] for b in released)
    assert all(b["release_days"] == "7" for b in blocks)


def test_released_blocks_include_late_and_on_time(an):
    assert an.block_all.on_time > 5 and an.block_all.late > 0


def test_block_owner_kinds_both_present(an):
    owners = {b.key for b in an.block_owners}
    assert {"Orthopedics", "S07", "S11"} <= owners


def test_generate_all_returns_both_files():
    cases, blocks = generate_all()
    assert cases == generate() and blocks == generate_blocks()


def test_planted_behaviours_are_visible(an):
    by = {a.key: a for a in an.by_surgeon}
    assert by["S05"].bias > 30 and by["S09"].bias < -15
    assert by["S10"].mae < by["S05"].mae


def test_late_first_case_surgeon_is_found():
    ds = load_dataset(ROOT / "examples" / "demo")
    an = analyze(ds, ds.policy.as_of)
    from or_util.metrics import first_case_starts

    s03 = [c for c in an.timed if c.surgeon == "S03"]
    other = [c for c in an.timed if c.surgeon != "S03"]
    assert first_case_starts(s03, an.policy)[0].rate < first_case_starts(other, an.policy)[0].rate


def test_better_estimate_beats_booked(an):
    b = an.backtest
    assert b.n > 800 and b.model.mae < b.booked.mae and b.model.within > b.booked.within
    assert b.mae_gain > 0.15


def test_cancellations_have_several_reasons(an):
    assert len(an.cancel.reasons) >= 5 and 0.02 < an.cancel.rate < 0.12


def test_overtime_and_turnover_present(an):
    assert an.overtime_all.total_minutes > 0 and an.turnover.overall.n > 300
    assert 20 < an.turnover.overall.median < 60


def test_no_case_crosses_midnight(an):
    assert all(c.out_room.date() == c.in_room.date() for c in an.timed
               if c.in_room and c.out_room)


def test_no_surgeon_or_room_overlap_beyond_planted(an):
    assert sum(f.rule == "OR002" for f in an.flags) == 3
    assert sum(f.rule == "OR003" for f in an.flags) == 3


def test_all_times_within_window_days(an):
    lo = datetime.combine(START, datetime.min.time())
    hi = datetime.combine(END, datetime.min.time()) + timedelta(days=1)
    assert all(lo <= c.in_room < hi for c in an.timed if c.in_room)


def test_example_report_is_html_with_three_charts():
    text = (ROOT / "docs" / "example-report.html").read_text(encoding="utf-8")
    assert text.count("<svg") == 3
