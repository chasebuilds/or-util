import csv
import io
import json

import pytest
from helpers import Builder, policy, rich

from or_util import __version__
from or_util.quality import RULES
from or_util.reports import (
    NOTE,
    accuracy_csv,
    block_days_csv,
    cancellations_csv,
    case_rows_csv,
    clock,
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


@pytest.fixture(scope="module")
def an():
    b = rich()
    b.case("X1", surgeon="S09", room="OR9", ctype="add-on", cancelled=True, reason="Equipment")
    b.case("BAD", surgeon="S10", room="OR8", in_room=None, incision=None)
    return b.run(policy(org_name="Test Co"))


def rows(text):
    return list(csv.reader(io.StringIO(text)))


@pytest.mark.parametrize("x,nd,want", [(None, 1, "-"), (1.234, 1, "1.2"), (1.25, 1, "1.2"),
                                       (2.0, 0, "2"), (-3.14159, 2, "-3.14")])
def test_num(x, nd, want):
    assert num(x, nd) == want


@pytest.mark.parametrize("x,nd,want", [(None, 1, "-"), (0.5, 1, "50.0%"), (0.123, 0, "12%"),
                                       (1, 0, "100%")])
def test_pct(x, nd, want):
    assert pct(x, nd) == want


@pytest.mark.parametrize("m,want", [(0, "00:00"), (450, "07:30"), (930, "15:30"), (1439, "23:59")])
def test_clock(m, want):
    assert clock(m) == want


def test_table_alignment_and_no_trailing_space():
    lines = table(["Name", "n"], [["a", "1"], ["bbb", "22"]])
    assert lines == ["  Name   n", "  a      1", "  bbb   22"]
    assert all(line == line.rstrip() for line in lines)


def test_table_without_rows():
    assert table(["A", "B"], []) == ["  A  B"]


def test_text_report_sections(an):
    text = to_text(an)
    for s in ("or-util report: Test Co", "Summary", "Rooms (", "Blocks by owner",
              "Turnover:", "Same-day cancellations:", "Duration accuracy", "By surgeon",
              "By procedure", "Better-estimate back-test", "Flags ("):
        assert s in text, s
    assert NOTE in text and text.endswith("\n")


def test_text_report_labels_measures_as_modeled(an):
    assert "modeled on common perioperative measures" in to_text(an)
    assert "not an official standard" in to_text(an)


def test_text_flag_limit(an):
    assert "showing 1" in to_text(an, 1)
    assert f"showing {len(an.flags)}" in to_text(an, None)
    assert f"showing {len(an.flags)}" in to_text(an, 0)


def test_text_with_no_flags():
    assert "  none" in to_text(rich().run())


def test_text_empty_input_does_not_crash():
    text = to_text(Builder().run())
    assert "no usable cases" in text and "Flags (0" in text


def test_json_structure(an):
    doc = json.loads(to_json(an))
    assert doc["tool"] == f"or-util {__version__}" and doc["org"] == "Test Co"
    for key in ("policy", "totals", "rooms", "blocks", "first_case", "turnover", "overtime",
                "cancellations", "accuracy", "estimates", "backtest", "rules", "flags"):
        assert key in doc
    assert set(doc["rules"]) == set(RULES)
    assert doc["totals"]["flags"] == len(doc["flags"]) == len(an.flags)


def test_json_is_deterministic_and_newline_terminated(an):
    assert to_json(an) == to_json(an) and to_json(an).endswith("}\n")


def test_json_rule_left_out_flag(an):
    rules = json.loads(to_json(an))["rules"]
    assert rules["OR009"]["left_out"] is True and rules["OR006"]["left_out"] is False


def test_json_none_for_missing_rates():
    doc = json.loads(to_json(Builder().run()))
    assert doc["cancellations"]["rate"] is None and doc["window"]["first"] is None


@pytest.mark.parametrize("fn,header", [
    (room_summary_csv, "room"), (owner_summary_csv, "owner"), (block_days_csv, "room"),
    (accuracy_csv, "kind"), (estimates_csv, "surgeon"), (cancellations_csv, "kind"),
])
def test_csv_outputs_parse_and_have_a_header(an, fn, header):
    out = rows(fn(an))
    assert out[0][0] == header and len(out) > 1
    assert all(len(r) == len(out[0]) for r in out)
    assert "\r" not in fn(an)


def test_room_summary_csv_values(an):
    out = {r[0]: r for r in rows(room_summary_csv(an))[1:]}
    assert float(out["OR1"][5]) == pytest.approx(an.rooms[0].utilization, abs=1e-4)


def test_block_days_csv_row_per_block_day(an):
    assert len(rows(block_days_csv(an))) - 1 == len(an.block_days)


def test_flags_csv_and_text(an):
    out = rows(flags_csv(an.flags))
    assert out[0][:3] == ["id", "rule", "severity"] and len(out) - 1 == len(an.flags)
    assert flags_text([]) == "No flags.\n"
    assert an.flags[0].id in flags_text(an.flags)


def test_flag_dict_has_title_and_line(an):
    d = flag_dict(an.flags[0])
    assert d["title"] == RULES[d["rule"]][0] and "line" in d and "message" in d


def test_cases_csv_marks_status(an):
    b = Builder()
    b.case("A", io=("08:00", "09:00"), booked=60)
    b.case("B", cancelled=True)
    b.case("C", sched=("10:00", "11:00"))
    b.case("D", day=an.as_of.replace(year=2099))
    a2 = b.run()
    out = {r[1]: r for r in rows(case_rows_csv(a2, b.cases))[1:]}
    assert out["A"][8] == "counted" and out["A"][11] == "0.0"
    assert out["B"][8] == "cancelled" and out["C"][8] == "no timing" and out["D"][8] == "left out"
    assert "OR010" in out["D"][12]


def test_cancellations_csv_has_reason_and_service_rows(an):
    kinds = {r[0] for r in rows(cancellations_csv(an))[1:]}
    assert kinds == {"reason", "service"}
