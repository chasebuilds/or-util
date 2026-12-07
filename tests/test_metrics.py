from datetime import timedelta

import pytest
from helpers import D0, Builder, hm, policy, rich

# room utilization -------------------------------------------------------------------------


def test_room_utilization_hand_numbers():
    b = Builder()
    b.case(io=("07:30", "11:30"))  # 240 of 480 staffed minutes
    an = b.run()
    assert an.room_all.utilization == 0.5 and an.room_all.room_days == 1
    assert an.room_all.staffed_minutes == 480 and an.room_all.used_minutes == 240


def test_room_utilization_clips_to_the_staffed_day():
    b = Builder()
    b.case(in_room=hm("06:30"), out_room=hm("08:30"))
    b.case(in_room=hm("14:30"), out_room=hm("17:00"), room="OR2", surgeon="S02")
    an = b.run()
    assert {r.key: r.used_minutes for r in an.rooms} == {"OR1": 60, "OR2": 60}


def test_room_utilization_counts_block_days_with_no_cases():
    b = Builder()
    b.block(room="OR2")
    b.case(io=("07:30", "11:30"))
    an = b.run()
    assert an.room_all.room_days == 2 and an.room_all.utilization == 0.25


def test_room_utilization_ignores_weekends_and_cancelled():
    b = Builder()
    sat = D0 + timedelta(days=5)
    b.case(day=sat, io=("08:00", "09:00"))
    b.case(cancelled=True, sched=("08:00", "09:00"))
    an = b.run()
    assert an.room_all.room_days == 0 and an.room_all.utilization is None


def test_room_utilization_follows_policy_hours():
    b = Builder()
    b.case(io=("08:00", "10:00"))
    assert b.run(policy(staffed_start=480, staffed_end=720)).room_all.utilization == 0.5


def test_room_utilization_counts_overlapping_minutes_once():
    b = Builder()
    b.case(io=("08:00", "10:00"))
    b.case(io=("09:00", "11:00"), surgeon="S02")  # overlaps 09:00 to 10:00 (OR002)
    an = b.run()
    assert an.room_all.used_minutes == 180 and an.rooms[0].cases == 2


def test_overtime_counts_overlapping_minutes_once():
    b = Builder()
    b.case(io=("14:00", "16:30"))
    b.case(io=("15:00", "16:00"), surgeon="S02")
    assert b.run().overtime_all.total_minutes == 60


def test_room_utilization_per_room_rows_sorted():
    b = Builder()
    b.case(io=("08:00", "09:00"), room="OR2", surgeon="S02")
    b.case(io=("08:00", "09:00"), room="OR1")
    assert [r.key for r in b.run().rooms] == ["OR1", "OR2"]


# first case --------------------------------------------------------------------------------
@pytest.mark.parametrize("in_room,on_time", [("07:25", True), ("07:30", True), ("07:35", True),
                                             ("07:36", False), ("08:15", False)])
def test_first_case_grace_boundary(in_room, on_time):
    b = Builder()
    b.case(sched=("07:30", "09:00"), in_room=hm(in_room), out_room=hm("09:00"))
    f = b.run().first_all
    assert (f.on_time == 1) is on_time and f.n == 1


def test_first_case_grace_is_configurable():
    b = Builder()
    b.case(sched=("07:30", "09:00"), in_room=hm("07:42"), out_room=hm("09:00"))
    assert b.run().first_all.on_time == 0
    assert b.run(policy(grace_minutes=15)).first_all.on_time == 1
    assert b.run(policy(grace_minutes=0)).first_all.on_time == 0


def test_first_case_uses_earliest_scheduled_elective_only():
    b = Builder()
    b.case(sched=("09:00", "10:00"), io=("09:00", "10:00"))
    b.case(sched=("07:30", "08:30"), in_room=hm("08:00"), out_room=hm("08:30"))
    b.case(sched=("07:00", "07:30"), io=("07:00", "07:30"), ctype="add-on", surgeon="S02")
    b.case(sched=("06:00", "07:00"), io=("06:00", "07:00"), ctype="emergency", surgeon="S03")
    f = b.run().first_all
    assert f.n == 1 and f.on_time == 0 and f.mean_late == 30


def test_first_case_without_in_room_drops_the_room_day():
    b = Builder()
    b.case(sched=("07:30", "08:30"))  # completed but no in-room time (OR004)
    b.case(sched=("09:00", "10:00"), io=("09:00", "10:00"))
    assert b.run().first_all.n == 0


def test_first_case_skips_cancelled_and_weekends():
    b = Builder()
    b.case(sched=("07:30", "08:30"), cancelled=True)
    b.case(sched=("09:00", "10:00"), io=("09:00", "10:00"))
    b.case(day=D0 + timedelta(days=5), sched=("07:30", "08:30"), io=("07:30", "08:30"),
           room="OR2")
    f = b.run().first_all
    assert f.n == 1 and f.on_time == 1


def test_first_case_per_room_rows():
    b = Builder()
    b.case(sched=("07:30", "08:30"), io=("07:30", "08:30"))
    b.case(sched=("07:30", "08:30"), in_room=hm("08:30"), out_room=hm("09:30"), room="OR2",
           surgeon="S02")
    rooms = {f.key: f.rate for f in b.run().first_rooms}
    assert rooms == {"OR1": 1.0, "OR2": 0.0}


def test_first_case_none_without_data():
    f = Builder().run().first_all
    assert f.n == 0 and f.rate is None and f.mean_late is None


# turnover ----------------------------------------------------------------------------------
def test_turnover_hand_number():
    b = Builder()
    b.case(io=("08:00", "10:00"))
    b.case(io=("10:35", "12:00"))
    t = b.run().turnover
    assert t.overall.n == 1 and t.overall.mean == 35


@pytest.mark.parametrize("gap,kept", [(0, True), (120, True), (121, False), (130, False)])
def test_turnover_cap_boundary(gap, kept):
    b = Builder()
    b.case(io=("07:30", "08:00"))
    out = hm("08:00") + timedelta(minutes=gap)
    b.case(in_room=out, out_room=out + timedelta(minutes=30))
    t = b.run().turnover
    assert (t.overall.n == 1) is kept and (t.over_cap == 1) is (not kept)


def test_turnover_cap_is_configurable():
    b = Builder()
    b.case(io=("07:30", "08:00"))
    b.case(io=("09:00", "10:00"))
    assert b.run().turnover.overall.n == 1
    assert b.run(policy(turnover_cap=30)).turnover.over_cap == 1


def test_turnover_same_room_and_day_only():
    b = Builder()
    b.case(io=("07:30", "08:00"), room="OR1")
    b.case(io=("08:30", "09:00"), room="OR2", surgeon="S02")
    b.case(io=("08:30", "09:00"), day=D0 + timedelta(days=1))
    assert b.run().turnover.overall.n == 0


def test_turnover_overlap_is_counted_not_averaged():
    b = Builder()
    b.case(io=("08:00", "09:30"))
    b.case(io=("09:00", "10:00"))
    t = b.run().turnover
    assert t.overlaps == 1 and t.overall.n == 0


def test_turnover_across_case_types_and_cancelled_skipped():
    b = Builder()
    b.case(io=("08:00", "09:00"))
    b.case(cancelled=True, sched=("09:00", "10:00"))
    b.case(io=("09:40", "10:30"), ctype="emergency", surgeon="S02")
    assert b.run().turnover.overall.mean == 40


def test_turnover_distribution_stats():
    b = Builder()
    t0 = hm("07:00")
    cur = t0
    for gap in (20, 30, 40, 50, 100):
        b.case(in_room=cur, out_room=cur + timedelta(minutes=30), surgeon=f"S{gap}")
        cur = cur + timedelta(minutes=30 + gap)
    b.case(in_room=cur, out_room=cur + timedelta(minutes=30), surgeon="S9")
    d = b.run().turnover.overall
    assert (d.n, d.median, d.p90) == (5, 40, 80) and d.mean == 48


def test_turnover_by_room():
    b = Builder()
    for room, gap in (("OR1", 30), ("OR2", 50)):
        b.case(io=("08:00", "09:00"), room=room, surgeon=room)
        out = hm("09:00") + timedelta(minutes=gap)
        b.case(in_room=out, out_room=out + timedelta(minutes=30), room=room, surgeon=room)
    assert {d.key: d.mean for d in b.run().turnover.rooms} == {"OR1": 30, "OR2": 50}


# overtime ----------------------------------------------------------------------------------
def test_overtime_hand_number():
    b = Builder()
    b.case(io=("14:50", "16:10"))
    o = b.run().overtime_all
    assert o.total_minutes == 40 and o.days_over == 1 and o.max_minutes == 40


@pytest.mark.parametrize("out,want", [("15:30", 0), ("15:31", 1), ("17:00", 90)])
def test_overtime_boundaries(out, want):
    b = Builder()
    b.case(io=("14:30", out))
    assert b.run().overtime_all.total_minutes == want


def test_overtime_starting_after_the_end():
    b = Builder()
    b.case(io=("16:00", "17:00"))
    assert b.run().overtime_all.total_minutes == 60


def test_overtime_emergency_excluded_by_default():
    b = Builder()
    b.case(io=("16:00", "17:00"), ctype="emergency")
    assert b.run().overtime_all.total_minutes == 0
    assert b.run(policy(overtime_emergency=True)).overtime_all.total_minutes == 60


def test_overtime_ignores_non_staffed_days():
    b = Builder()
    b.case(day=D0 + timedelta(days=5), io=("16:00", "17:00"))
    assert b.run().overtime_all.total_minutes == 0


def test_overtime_sums_cases_and_means_per_room_day():
    b = Builder()
    b.case(io=("15:00", "16:00"))
    b.case(io=("16:10", "16:40"))
    b.case(io=("08:00", "09:00"), room="OR2", surgeon="S02")
    o = b.run().overtime_all
    assert o.total_minutes == 30 + 30 and o.room_days == 2 and o.mean_per_day == 30
    assert o.days_over == 1


def test_overtime_follows_staffed_end():
    b = Builder()
    b.case(io=("14:30", "16:00"))
    assert b.run(policy(staffed_end=16 * 60)).overtime_all.total_minutes == 0


# cancellations -----------------------------------------------------------------------------
def test_cancellation_rate_hand_number():
    b = Builder()
    for i in range(38):
        b.case(f"A{i}", room=f"R{i}", surgeon=f"S{i}")
    b.case("X1", cancelled=True, reason="Patient illness", room="RX", surgeon="SX")
    b.case("X2", cancelled=True, reason="patient illness", room="RY", surgeon="SY")
    c = b.run().cancel
    assert (c.same_day, c.booked, c.rate) == (2, 40, 0.05)
    assert c.reasons == [("Patient illness", 2, 1.0)]


def test_cancellation_earlier_leaves_the_denominator():
    b = Builder()
    for i in range(9):
        b.case(f"A{i}", room=f"R{i}", surgeon=f"S{i}")
    b.case("X1", cancelled=True, cancel_date=D0 - timedelta(days=1))
    b.case("X2", cancelled=True, cancel_date=D0)
    b.case("X3", cancelled=True)
    c = b.run().cancel
    assert (c.same_day, c.earlier, c.booked) == (2, 1, 11)


def test_cancellation_emergencies_not_counted():
    b = Builder()
    b.case(ctype="emergency", cancelled=True)
    b.case()
    c = b.run().cancel
    assert (c.booked, c.same_day) == (1, 0)


def test_cancellation_reasons_ordered_and_blank_labelled():
    b = Builder()
    for reason in ("B", "A", "A", "", "B", "A"):
        b.case(cancelled=True, reason=reason)
    r = b.run().cancel.reasons
    assert [x[0] for x in r] == ["A", "B", "(no reason given)"]
    assert r[0][1] == 3 and r[0][2] == 0.5


def test_cancellation_by_service():
    b = Builder()
    b.case(service="Ortho")
    b.case(service="Ortho", cancelled=True)
    b.case(service="ENT", surgeon="S2")
    s = {k: (a, n, r) for k, a, n, r in b.run().cancel.services}
    assert s == {"Ortho": (2, 1, 0.5), "ENT": (1, 0, 0.0)}


def test_cancellation_none_without_cases():
    c = Builder().run().cancel
    assert c.rate is None and c.reasons == []


def test_cancel_reasons_with_no_cancels():
    b = Builder()
    b.case()
    assert b.run().cancel.reasons == []


# analysis totals -----------------------------------------------------------------------------
def test_totals_on_rich_set():
    an = rich().run()
    t = an.totals
    assert t["cases_read"] > 100 and t["cases_used"] == t["cases_read"]
    assert t["rooms"] == 2 and t["surgeons"] == 2 and t["cancelled"] == 1
    assert t["flags"] == 0 and t["errors"] == 0


def test_rich_set_block_and_room_numbers_are_sane():
    an = rich().run()
    assert 0 < an.block_all.utilization <= 1
    assert 0 < an.room_all.utilization <= 1
    assert an.first_all.rate is not None


def test_empty_input_is_handled():
    an = Builder().run()
    assert an.first is None and an.totals["cases_used"] == 0
    assert an.accuracy_all.n == 0 and an.backtest.n == 0 and an.block_days == []


def test_window_dates():
    b = Builder()
    b.case(day=D0)
    b.case(day=D0 + timedelta(days=9), room="R2")
    an = b.run()
    assert (an.first, an.last) == (D0, D0 + timedelta(days=9))
