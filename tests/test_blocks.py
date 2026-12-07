from datetime import date, timedelta

import pytest
from helpers import AS_OF, D0, Builder, hm, policy

from or_util.blocks import expand, release_status, summarize


def days_of(b: Builder, pol=None):
    return b.run(pol).block_days


def three_cases():
    b = Builder()
    b.block()
    b.case(io=("07:35", "09:05"))
    b.case(io=("09:35", "11:05"))
    b.case(io=("11:35", "13:35"))
    return b


def test_hand_worked_block_utilization():
    (d,) = days_of(three_cases())
    assert (d.allocated, d.in_block, d.credit, d.used) == (480, 300, 60, 360)
    assert d.used / d.allocated == 0.75 and d.cases == 3 and d.status == "unreleased"


@pytest.mark.parametrize("credit,want", [(0, 300), (15, 330), (30, 360), (60, 360), (120, 360)])
def test_turnover_credit_is_capped_by_the_gap(credit, want):
    (d,) = days_of(three_cases(), policy(turnover_credit=credit))
    assert d.used == want


def test_credit_is_the_gap_when_smaller():
    b = Builder()
    b.block()
    b.case(io=("08:00", "09:00"))
    b.case(io=("09:20", "10:00"))
    (d,) = days_of(b)
    assert d.credit == 20


def test_no_credit_for_the_last_case_or_a_case_after_the_block():
    b = Builder()
    b.block(end="12:00")
    b.case(io=("08:00", "09:00"))
    b.case(io=("12:30", "13:30"))
    (d,) = days_of(b)
    assert d.credit == 0 and d.in_block == 60


def test_no_credit_when_next_case_starts_after_the_block_ends():
    b = Builder()
    b.block(end="09:30")
    b.case(io=("08:00", "09:00"))
    b.case(io=("09:40", "10:30"))
    (d,) = days_of(b)
    assert d.credit == 0


def test_case_running_past_block_end_is_clipped():
    b = Builder()
    b.block(end="09:00")
    b.case(io=("08:00", "10:00"))
    (d,) = days_of(b)
    assert d.in_block == 60


def test_case_before_block_start_is_clipped():
    b = Builder()
    b.block(start="08:00")
    b.case(io=("07:30", "08:30"))
    (d,) = days_of(b)
    assert d.in_block == 30


def test_used_is_capped_at_allocated():
    b = Builder()
    b.block(start="08:00", end="09:00")
    b.case(io=("08:00", "08:50"))
    b.case(io=("08:55", "09:30"))
    (d,) = days_of(b)
    assert d.used == 60 and d.allocated == 60


def test_other_owner_minutes_are_counted_apart():
    b = Builder()
    b.block(owner="Urology")
    b.case(io=("08:00", "09:00"))
    (d,) = days_of(b)
    assert d.in_block == 0 and d.other == 60 and d.cases == 0


@pytest.mark.parametrize("owner,matches", [("Orthopedics", True), ("orthopedics", True),
                                           ("S01", True), ("s01", True), ("S02", False),
                                           ("General Surgery", False)])
def test_owner_matches_service_or_surgeon(owner, matches):
    b = Builder()
    b.block(owner=owner)
    b.case(io=("08:00", "09:00"))
    (d,) = days_of(b)
    assert (d.cases == 1) is matches


def test_cancelled_and_other_room_cases_do_not_count():
    b = Builder()
    b.block()
    b.case(io=("08:00", "09:00"), room="OR2")
    b.case(cancelled=True, sched=("08:00", "09:00"))
    (d,) = days_of(b)
    assert d.in_block == 0 and d.other == 0


@pytest.mark.parametrize("released,days,want", [
    (None, 7, "unreleased"), (D0 - timedelta(days=7), 7, "released on time"),
    (D0 - timedelta(days=8), 7, "released on time"), (D0 - timedelta(days=6), 7, "released late"),
    (D0, 7, "released late"), (D0 - timedelta(days=3), None, "released")])
def test_release_status(released, days, want):
    b = Builder()
    blk = b.block(released=released, release_days=days)
    assert release_status(blk, D0) == want


def test_unowned_block_status():
    b = Builder()
    blk = b.block(owner="")
    assert release_status(blk, D0) == "unowned"


def test_released_blocks_leave_the_denominator_by_default():
    b = Builder()
    b.block(released=D0 - timedelta(days=10), release_days=7)
    b.block(room="OR2")
    b.case(io=("08:00", "11:30"), room="OR2")
    an = b.run()
    assert an.block_all.counted_days == 1 and an.block_all.allocated == 480
    assert an.block_all.on_time == 1
    an2 = b.run(policy(count_released=True))
    assert an2.block_all.counted_days == 2 and an2.block_all.allocated == 960


def test_late_release_stays_in_the_denominator():
    b = Builder()
    b.block(released=D0 - timedelta(days=2), release_days=7)
    b.block(room="OR2", released=D0 - timedelta(days=3))  # no deadline: treated as on time
    an = b.run()
    assert an.block_all.late == 1 and an.block_all.counted_days == 1
    assert an.block_all.allocated == 480 and an.block_all.utilization == 0


def test_no_credit_for_the_gap_before_another_services_case():
    b = Builder()
    b.block()
    b.case(io=("08:00", "09:00"))
    b.case(io=("09:20", "10:00"), service="Urology", surgeon="S09")
    b.case(io=("10:20", "11:00"))
    (d,) = days_of(b)
    assert d.credit == 0 and d.in_block == 100 and d.other == 40


def test_unowned_never_counts():
    b = Builder()
    b.block(owner="")
    an = b.run(policy(count_released=True))
    assert an.block_all.counted_days == 0 and an.block_all.unowned == 1
    assert an.block_all.utilization is None


def test_empty_unreleased_counts():
    b = Builder()
    b.block()
    b.block(room="OR2", owner="Urology")
    b.case(io=("08:00", "09:00"), room="OR2")
    an = b.run()
    assert an.block_all.unreleased == 2 and an.block_all.unreleased_empty == 1


def test_weekday_block_expands_across_the_window():
    b = Builder()
    b.block(day=None, weekday=0)
    for k in range(4):
        b.case(day=D0 + timedelta(days=7 * k), io=("08:00", "09:00"))
    an = b.run()
    assert len(an.block_days) == 4
    assert [d.day for d in an.block_days] == [D0 + timedelta(days=7 * k) for k in range(4)]


def test_weekday_block_does_not_expand_past_as_of():
    b = Builder()
    b.block(day=None, weekday=0)
    b.case(day=D0, io=("08:00", "09:00"))
    b.case(day=D0 + timedelta(days=28), io=("08:00", "09:00"))
    an = b.run(as_of=D0 + timedelta(days=14))
    assert [d.day for d in an.block_days] == [D0]


def test_dated_row_replaces_overlapping_weekday_row_only():
    b = Builder()
    b.block(day=None, weekday=0, start="07:30", end="11:30", owner="Urology")
    b.block(day=None, weekday=0, start="11:30", end="15:30", owner="Gynecology")
    b.block(day=D0, start="07:30", end="11:30", owner="")
    b.case(day=D0, room="OR9", io=("08:00", "09:00"))
    b.case(day=D0 + timedelta(days=7), io=("08:00", "09:00"))
    an = b.run()
    first = [d for d in an.block_days if d.day == D0]
    assert [(d.owner, d.status) for d in first] == [("", "unowned"), ("Gynecology", "unreleased")]


def test_rows_with_bad_cells_are_skipped():
    b = Builder()
    b.block(bad=("start",))
    b.case(io=("08:00", "09:00"))
    assert b.run().block_days == []


def test_dated_block_after_as_of_is_ignored():
    b = Builder()
    b.block(day=AS_OF + timedelta(days=2))
    assert b.run().block_days == []


def test_expand_function_sorted_and_empty_window():
    b = Builder()
    b.block(day=D0 + timedelta(days=1), room="OR2")
    b.block(day=D0, room="OR1")
    got = expand(b.blocks, None, None, AS_OF)
    assert [d for _, d in got] == [D0, D0 + timedelta(days=1)]
    b2 = Builder()
    b2.block(day=None, weekday=0)
    assert expand(b2.blocks, None, None, AS_OF) == []


def test_summaries_by_owner_and_room():
    b = Builder()
    b.block(owner="Orthopedics")
    b.block(room="OR2", owner="Urology")
    b.case(io=("08:00", "11:30"))
    an = b.run()
    assert [s.key for s in an.block_owners] == ["Orthopedics", "Urology"]
    assert [s.key for s in an.block_rooms] == ["OR1", "OR2"]
    assert an.block_owners[0].utilization == pytest.approx((210 + 0) / 480)


def test_summary_of_nothing():
    s = summarize("x", [], policy())
    assert s.utilization is None and s.block_days == 0


def test_block_owner_labels_group_case_insensitively():
    b = Builder()
    b.block(owner="Orthopedics")
    b.block(day=D0 + timedelta(days=1), owner="orthopedics")
    assert len(b.run().block_owners) == 1


def test_case_dates_outside_dates_still_expand_between_first_and_last():
    b = Builder()
    b.block(day=None, weekday=2)
    b.case(day=D0, io=("08:00", "09:00"))
    b.case(day=D0 + timedelta(days=14), io=("08:00", "09:00"))
    days = [d.day for d in b.run().block_days]
    assert days == [D0 + timedelta(days=2), D0 + timedelta(days=9)]


def test_used_minutes_property_ignores_negative_credit():
    (d,) = days_of(three_cases(), policy(turnover_credit=0))
    assert d.used == 300 and d.counted


def test_hm_helper_used_for_block_times():
    assert hm("07:30").hour == 7 and date(2026, 3, 2) == D0
