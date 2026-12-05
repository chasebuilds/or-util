from dataclasses import replace
from datetime import date, timedelta

import pytest
from helpers import AS_OF, D0, Builder, hm, policy, rules

from or_util.model import Policy
from or_util.quality import LEFT_OUT_RULES, RULES, check


def one(b: Builder, rule: str, **kw):
    an = b.run(**kw)
    return [f for f in an.flags if f.rule == rule]


def test_rule_table_shape():
    assert list(RULES) == [f"OR{i:03d}" for i in range(1, 13)]
    assert all(sev in ("error", "warning") for _, sev in RULES.values())
    assert LEFT_OUT_RULES == {"OR001", "OR005", "OR009", "OR010"}


def test_clean_case_has_no_flags():
    b = Builder()
    b.case(io=("08:00", "09:30"), sched=("07:30", "09:00"), booked=90)
    assert b.run().flags == []


# OR001 -----------------------------------------------------------------------------------
@pytest.mark.parametrize("field,value,pair", [
    ("incision", "07:50", "incision is before in_room"),
    ("close", "08:05", "close is before incision"),
    ("out_room", "09:00", "out_of_room is before close"),
])
def test_or001_each_pair(field, value, pair):
    b = Builder()
    c = b.case(io=("08:00", "09:30"))
    b.cases[0] = replace(c, **{field: hm(value)})
    (f,) = one(b, "OR001")
    assert pair in f.message and f.severity == "error"


def test_or001_equal_times_are_fine():
    b = Builder()
    b.case(io=("08:00", "09:30"), incision=hm("08:00"))
    assert one(b, "OR001") == []


def test_or001_skips_missing_times_and_checks_the_rest():
    b = Builder()
    b.case(io=("08:00", "09:30"), incision=None, close=None, out_room=hm("07:00"))
    assert len(one(b, "OR001")) == 1


def test_or001_case_is_left_out_of_timing_metrics():
    b = Builder()
    b.case(io=("08:00", "09:30"), incision=hm("07:00"))
    an = b.run()
    assert an.totals["cases_used"] == 1 and an.timed == []


def test_or001_one_flag_per_case_even_with_two_bad_pairs():
    b = Builder()
    b.case(in_room=hm("09:00"), incision=hm("08:00"), close=hm("07:00"), out_room=hm("06:00"))
    assert len(one(b, "OR001")) == 1


# OR002 -----------------------------------------------------------------------------------
def test_or002_overlap_flags_the_later_case():
    b = Builder()
    b.case(io=("08:00", "09:30"))
    b.case(io=("09:20", "10:30"))
    (f,) = one(b, "OR002")
    assert f.subject == "C003" and "C002" in f.message and f.severity == "warning"


def test_or002_touching_is_not_overlap():
    b = Builder()
    b.case(io=("08:00", "09:30"))
    b.case(io=("09:30", "10:30"))
    assert one(b, "OR002") == []


def test_or002_other_room_or_day_is_not_overlap():
    b = Builder()
    b.case(io=("08:00", "09:30"))
    b.case(io=("09:00", "10:30"), room="OR2")
    b.case(io=("09:00", "10:30"), day=D0 + timedelta(days=1))
    assert one(b, "OR002") == []


def test_or002_long_case_overlapping_two_later_cases():
    b = Builder()
    b.case(io=("08:00", "12:00"))
    b.case(io=("09:00", "09:30"))
    b.case(io=("10:00", "10:30"))
    assert len(one(b, "OR002")) == 2


def test_or002_cancelled_cases_are_not_overlap():
    b = Builder()
    b.case(io=("08:00", "09:30"))
    b.case(io=("09:00", "10:30"), cancelled=True)
    assert one(b, "OR002") == []


# OR003 -----------------------------------------------------------------------------------
def test_or003_surgeon_in_two_rooms():
    b = Builder()
    b.case(io=("08:00", "09:30"), room="OR1")
    b.case(io=("09:00", "10:30"), room="OR2")
    (f,) = one(b, "OR003")
    assert "S01" in f.message and "OR1" in f.message and f.subject == "C003"


def test_or003_same_room_is_or002_only():
    b = Builder()
    b.case(io=("08:00", "09:30"))
    b.case(io=("09:00", "10:30"))
    assert one(b, "OR003") == [] and len(one(b, "OR002")) == 1


def test_or003_different_surgeons_and_sequential_are_fine():
    b = Builder()
    b.case(io=("08:00", "09:30"), room="OR1")
    b.case(io=("09:00", "10:30"), room="OR2", surgeon="S02")
    b.case(io=("09:30", "10:30"), room="OR3")
    assert one(b, "OR003") == []


def test_or003_blank_surgeon_is_ignored():
    b = Builder()
    b.case(io=("08:00", "09:30"), room="OR1", surgeon="")
    b.case(io=("09:00", "10:30"), room="OR2", surgeon="")
    assert one(b, "OR003") == []


# OR004 -----------------------------------------------------------------------------------
@pytest.mark.parametrize("field", ["in_room", "incision", "close", "out_room"])
def test_or004_missing_each_time(field):
    b = Builder()
    c = b.case(io=("08:00", "09:30"))
    b.cases[0] = replace(c, **{field: None})
    (f,) = one(b, "OR004")
    assert f.severity == "error"


def test_or004_names_every_missing_time():
    b = Builder()
    b.case(in_room=hm("08:00"))
    (f,) = one(b, "OR004")
    assert "incision, close, out_of_room" in f.message


def test_or004_not_for_cancelled_or_future():
    b = Builder()
    b.case(cancelled=True)
    b.case(day=AS_OF + timedelta(days=3))
    assert one(b, "OR004") == []


def test_or004_not_for_values_that_could_not_be_read():
    b = Builder()
    c = b.case(io=("08:00", "09:30"))
    b.cases[0] = replace(c, in_room=None, bad=("in_room",))
    assert one(b, "OR004") == [] and len(one(b, "OR011")) == 1


# OR005 -----------------------------------------------------------------------------------
def test_or005_cancelled_with_in_room():
    b = Builder()
    b.case(cancelled=True, in_room=hm("08:00"))
    (f,) = one(b, "OR005")
    assert f.severity == "error"
    an = b.run()
    assert an.totals["cancelled"] == 1 and an.timed == []


def test_or005_cancelled_without_times_is_fine():
    b = Builder()
    b.case(cancelled=True, sched=("08:00", "09:00"))
    assert b.run().flags == []


def test_or005_cancelled_with_out_of_order_times_is_only_or005():
    b = Builder()
    b.case(cancelled=True, in_room=hm("09:00"), incision=hm("08:00"))
    assert rules(b.run()) == ["OR005"]


# OR006 -----------------------------------------------------------------------------------
@pytest.mark.parametrize("minutes,flagged", [(9, True), (10, False), (11, False), (600, False),
                                             (601, True), (700, True)])
def test_or006_floor_and_ceiling(minutes, flagged):
    b = Builder()
    start = hm("01:00")
    b.case(in_room=start, out_room=start + timedelta(minutes=minutes))
    assert bool(one(b, "OR006")) is flagged


def test_or006_ratio_against_procedure_median():
    b = Builder()
    for i in range(9):
        b.case(io=(f"{7 + i}:00", f"{7 + i}:50"), room=f"R{i}", surgeon=f"S{i}")
    b.case(io=("07:00", "11:30"), room="R9", surgeon="S9")
    (f,) = one(b, "OR006")
    assert "median of 50" in f.message and f.subject == "C011"


def test_or006_too_short_against_median():
    b = Builder()
    for i in range(9):
        b.case(io=(f"{7 + i}:00", f"{9 + i}:00"), room=f"R{i}", surgeon=f"S{i}")
    b.case(io=("07:00", "07:30"), room="R9", surgeon="S9")
    assert len(one(b, "OR006")) == 1


def test_or006_ratio_needs_enough_cases():
    b = Builder()
    for i in range(3):
        b.case(io=(f"{7 + i}:00", f"{7 + i}:50"), room=f"R{i}", surgeon=f"S{i}")
    b.case(io=("07:00", "11:30"), room="R9", surgeon="S9")
    assert one(b, "OR006") == []


def test_or006_zero_length_room_time():
    b = Builder()
    b.case(in_room=hm("08:00"), out_room=hm("08:00"))
    assert len(one(b, "OR006")) == 1


def test_or006_respects_custom_limits():
    b = Builder()
    b.case(io=("08:00", "08:20"))
    assert one(b, "OR006") == []
    an = b.run(policy(min_case_minutes=30))
    assert [f.rule for f in an.flags] == ["OR006"]


def test_or006_procedure_basis_uses_incision_to_close():
    b = Builder()
    b.case(in_room=hm("08:00"), incision=hm("08:10"), close=hm("08:15"), out_room=hm("09:00"))
    assert one(b, "OR006") == []
    assert len(one(b, "OR006", pol=policy(basis="procedure"))) == 1


# OR007 -----------------------------------------------------------------------------------
def test_or007_block_without_owner():
    b = Builder()
    b.block(owner="")
    b.block(owner="Orthopedics", room="OR2")
    (f,) = one(b, "OR007")
    assert f.source == "blocks" and f.row == 2 and f.subject.startswith("OR1")


def test_or007_weekday_block_label():
    b = Builder()
    b.block(owner="", day=None, weekday=2)
    assert "Wed" in one(b, "OR007")[0].subject


# OR008 -----------------------------------------------------------------------------------
@pytest.mark.parametrize("time_,flagged", [("07:29", True), ("07:30", False), ("12:00", False),
                                           ("15:29", False), ("15:30", True), ("22:00", True)])
def test_or008_hours_boundaries(time_, flagged):
    b = Builder()
    s = hm(time_)
    b.case(in_room=s, out_room=s + timedelta(minutes=30))
    assert bool(one(b, "OR008")) is flagged


def test_or008_weekend_elective_flagged_emergency_not():
    b = Builder()
    sat = D0 + timedelta(days=5)
    b.case(day=sat, io=("10:00", "11:00"), room="OR1")
    b.case(day=sat, io=("10:00", "11:00"), room="OR2", surgeon="S02", ctype="emergency")
    b.case(day=sat, io=("10:00", "11:00"), room="OR3", surgeon="S03", ctype="add-on")
    got = one(b, "OR008")
    assert sorted(f.subject for f in got) == ["C002", "C004"]


def test_or008_night_emergency_not_flagged():
    b = Builder()
    b.case(io=("02:00", "03:00"), ctype="emergency")
    assert one(b, "OR008") == []


def test_or008_follows_policy_hours_and_days():
    b = Builder()
    b.case(io=("06:00", "07:00"))
    assert len(one(b, "OR008")) == 1
    assert one(b, "OR008", pol=policy(staffed_start=300)) == []
    b2 = Builder()
    b2.case(io=("10:00", "11:00"))
    assert one(b2, "OR008", pol=policy(staffed_days=(1, 2))) != []


# OR009 -----------------------------------------------------------------------------------
def test_or009_second_occurrence_flagged_and_left_out():
    b = Builder()
    b.case("X1", io=("08:00", "09:00"))
    b.case("X1", io=("08:00", "09:00"))
    b.case("X1", io=("08:00", "09:00"))
    got = one(b, "OR009")
    assert [f.row for f in got] == [3, 4] and "line 2" in got[0].message
    assert b.run().totals["cases_used"] == 1


def test_or009_duplicates_do_not_cause_overlap_flags():
    b = Builder()
    b.case("X1", io=("08:00", "09:00"))
    b.case("X1", io=("08:00", "09:00"))
    assert rules(b.run()) == ["OR009"]


def test_or009_case_ids_are_case_sensitive():
    b = Builder()
    b.case("x1", io=("08:00", "09:00"))
    b.case("X1", io=("10:00", "11:00"))
    assert one(b, "OR009") == []


# OR010 -----------------------------------------------------------------------------------
def test_or010_future_date():
    b = Builder()
    b.case(day=AS_OF + timedelta(days=1))
    b.case(day=AS_OF)
    (f,) = one(b, "OR010")
    assert f.row == 2 and f.severity == "error"
    assert b.run().totals["cases_used"] == 1


def test_or010_uses_the_as_of_argument():
    b = Builder()
    b.case(day=date(2026, 3, 10))
    assert one(b, "OR010", as_of=date(2026, 3, 9)) != []
    assert one(b, "OR010", as_of=date(2026, 3, 10)) == []


# OR011 -----------------------------------------------------------------------------------
def test_or011_lists_the_columns():
    b = Builder()
    c = b.case(io=("08:00", "09:00"))
    b.cases[0] = replace(c, bad=("booked_minutes", "in_room"))
    (f,) = one(b, "OR011")
    assert "booked_minutes, in_room" in f.message


def test_or011_case_without_a_date_is_left_out():
    b = Builder()
    c = b.case(io=("08:00", "09:00"))
    b.cases[0] = replace(c, day=None, bad=("date",))
    an = b.run()
    assert rules(an) == ["OR011"] and an.totals["cases_used"] == 0


def test_or011_block_cells():
    b = Builder()
    b.block(bad=("start",))
    (f,) = one(b, "OR011")
    assert f.source == "blocks"


# OR012 -----------------------------------------------------------------------------------
def test_or012_unrecognized_type():
    b = Builder()
    b.case(io=("08:00", "09:00"), type_known=False)
    (f,) = one(b, "OR012")
    assert f.severity == "warning" and "elective" in f.message


# whole-run behaviour ------------------------------------------------------------------------
def test_flag_ids_are_numbered_per_rule_in_order():
    b = Builder()
    for _ in range(3):
        b.case("X1", io=("08:00", "09:00"))
    ids = [f.id for f in b.run().flags]
    assert ids == ["OR009-001", "OR009-002"]


def test_flags_sorted_by_rule_then_line():
    b = Builder()
    b.case(day=AS_OF + timedelta(days=1))
    b.case("X", in_room=hm("09:00"), incision=hm("08:00"))
    b.case(io=("08:00", "09:00"), type_known=False)
    got = rules(b.run())
    assert got == sorted(got) and {"OR001", "OR010", "OR012"} <= set(got)


def test_check_returns_drop_sets():
    b = Builder()
    b.case("X", io=("08:00", "09:00"))
    b.case("X", io=("08:00", "09:00"))
    b.case(in_room=hm("09:00"), incision=hm("08:00"))
    out = check(b.dataset(), AS_OF)
    assert out.dropped == {3} and out.no_timing == {4}


@pytest.mark.parametrize("rule", sorted(RULES))
def test_every_rule_has_a_title_and_severity(rule):
    title, sev = RULES[rule]
    assert title and sev in ("error", "warning")


def test_default_policy_matches_loader_defaults():
    p = Policy()
    assert (p.staffed_start, p.staffed_end, p.staffed_days) == (450, 930, (0, 1, 2, 3, 4))
