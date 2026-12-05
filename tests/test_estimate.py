from datetime import timedelta

import pytest
from helpers import D0, Builder, hm, policy

from or_util.estimate import Estimator, accuracy, backtest, estimate_table, make_samples


def acc(b: Builder, **kw):
    return b.run(policy(**kw) if kw else None).accuracy_all


def test_accuracy_hand_numbers():
    b = Builder()
    for i, (bk, act) in enumerate(((60, 75), (90, 85), (120, 150))):
        s = hm("07:00") + timedelta(hours=i * 4)
        b.case(booked=bk, in_room=s, out_room=s + timedelta(minutes=act), room=f"R{i}",
               surgeon=f"S{i}")
    a = acc(b)
    assert a.n == 3 and a.bias == pytest.approx(40 / 3) and a.mae == pytest.approx(50 / 3)
    assert a.within == pytest.approx(2 / 3)
    assert a.mean_booked == 90 and a.mean_actual == pytest.approx(310 / 3)


@pytest.mark.parametrize("err,inside", [(15, True), (-15, True), (16, False), (-16, False),
                                        (0, True)])
def test_within_boundary_is_inclusive(err, inside):
    b = Builder()
    b.case(booked=60, in_room=hm("08:00"), out_room=hm("08:00") + timedelta(minutes=60 + err))
    assert (acc(b).within == 1.0) is inside


def test_within_minutes_is_configurable():
    b = Builder()
    b.case(booked=60, in_room=hm("08:00"), out_room=hm("09:20"))
    assert acc(b).within == 0.0
    assert acc(b, within_minutes=20).within == 1.0


def test_booked_falls_back_to_the_scheduled_slot():
    b = Builder()
    b.case(sched=("08:00", "09:00"), io=("08:00", "09:30"))
    a = acc(b)
    assert a.mean_booked == 60 and a.bias == 30


def test_no_booked_value_means_no_accuracy_row():
    b = Builder()
    b.case(io=("08:00", "09:30"))
    assert acc(b).n == 0


def test_procedure_basis_changes_actual():
    b = Builder()
    b.case(booked=60, io=("08:00", "09:30"))  # incision 08:10, close 09:25: 75 min
    assert acc(b).mean_actual == 90
    assert acc(b, basis="procedure").mean_actual == 75


def test_cancelled_and_left_out_cases_do_not_count():
    b = Builder()
    b.case(booked=60, io=("08:00", "09:00"))
    b.case(booked=60, cancelled=True, io=("10:00", "11:00"), room="R2", surgeon="S2")
    b.case(booked=60, in_room=hm("12:00"), incision=hm("11:00"), room="R3", surgeon="S3")
    assert acc(b).n == 1


def test_accuracy_function_empty():
    a = accuracy("x", [], 15)
    assert a.n == 0 and a.mae is None and a.bias is None and a.within is None


def test_by_surgeon_and_procedure_groups_sorted_by_n():
    b = Builder()
    for i in range(3):
        b.case(booked=60, io=(f"{7 + 2 * i}:00", f"{8 + 2 * i}:00"), surgeon="S01",
               procedure="Knee")
    b.case(booked=60, io=("08:00", "09:00"), room="R2", surgeon="S02", procedure="Hip")
    an = b.run()
    assert [(a.key, a.n) for a in an.by_surgeon] == [("S01", 3), ("S02", 1)]
    assert [(a.key, a.n) for a in an.by_procedure] == [("Knee", 3), ("Hip", 1)]


def test_blank_surgeon_grouped_as_none():
    b = Builder()
    b.case(booked=60, io=("08:00", "09:00"), surgeon="")
    assert b.run().by_surgeon[0].key == "(none)"


def test_group_labels_case_insensitive():
    b = Builder()
    b.case(booked=60, io=("08:00", "09:00"), procedure="Knee")
    b.case(booked=60, io=("10:00", "11:00"), procedure="KNEE")
    assert [(a.key, a.n) for a in b.run().by_procedure] == [("Knee", 2)]


# estimator ---------------------------------------------------------------------------------
def history(b: Builder, minutes, *, surgeon="S01", procedure="Knee arthroscopy",
            service="Orthopedics", start=0,
            booked=None):
    for i, m in enumerate(minutes):
        day = D0 + timedelta(days=start + i)
        b.case(day=day, surgeon=surgeon, procedure=procedure, service=service, booked=booked,
               in_room=hm("08:00", day), out_room=hm("08:00", day) + timedelta(minutes=m))


def test_better_estimate_hand_example():
    b = Builder()
    history(b, [70, 80, 120])
    day = D0 + timedelta(days=3)
    b.case(day=day, booked=60, in_room=hm("08:00", day), out_room=hm("09:25", day))
    bt = b.run().backtest
    assert bt.n == 1 and bt.booked.mae == 25 and bt.model.mae == 5
    assert bt.basis["surgeon+procedure"] == 1


def test_estimator_levels_and_min_history():
    b = Builder()
    history(b, [60, 70, 80], surgeon="S01")
    history(b, [100, 100, 100], surgeon="S02", start=10)
    samples = make_samples(b.cases, policy())
    est = Estimator(3)
    for s in samples:
        est.add(s.case, s.actual)
    probe = b.case(surgeon="S01")
    assert est.estimate(probe) == (70, "surgeon+procedure")
    other = b.case(surgeon="S09")
    assert est.estimate(other) == (90, "service+procedure")
    odd = b.case(surgeon="S09", procedure="Hip")
    assert est.estimate(odd) == (90, "service")
    nobody = b.case(surgeon="S09", procedure="Hip", service="ENT")
    assert est.estimate(nobody) is None


@pytest.mark.parametrize("n,expect", [(2, None), (3, 70)])
def test_min_history_threshold(n, expect):
    b = Builder()
    history(b, [60, 70, 80][:n])
    est = Estimator(3)
    for s in make_samples(b.cases, policy()):
        est.add(s.case, s.actual)
    got = est.estimate(b.case())
    assert (got[0] if got else None) == expect


def test_estimator_min_history_is_configurable():
    b = Builder()
    history(b, [60, 70])
    est = Estimator(2)
    for s in make_samples(b.cases, policy()):
        est.add(s.case, s.actual)
    assert est.estimate(b.case())[0] == 65


def test_backtest_never_uses_the_same_day():
    b = Builder()
    for i in range(6):
        b.case(booked=60, in_room=hm(f"{7 + i}:00"), out_room=hm(f"{7 + i}:50"),
               room=f"R{i}", surgeon="S01")
    assert b.run().backtest.n == 0


def test_backtest_uses_earlier_days_only_not_later_ones():
    b = Builder()
    history(b, [60, 60, 60, 60], booked=60)
    history(b, [200], start=4, booked=60)
    bt = b.run().backtest
    assert bt.model.mae == pytest.approx(140 / 2)  # day 3 sees 60,60,60; day 4 sees four 60s
    assert bt.n == 2


def test_backtest_counts_no_history():
    b = Builder()
    history(b, [60, 60], booked=60)
    bt = b.run().backtest
    assert bt.no_history == 2 and bt.n == 0 and bt.mae_gain is None


def test_backtest_gain_sign():
    b = Builder()
    history(b, [100] * 8, booked=60)
    bt = b.run().backtest
    assert bt.mae_gain == 1.0 and bt.model.mae == 0 and bt.booked.mae == 40


def test_backtest_function_direct():
    b = Builder()
    history(b, [100] * 5, booked=100)
    bt = backtest(make_samples(b.cases, policy()), policy())
    assert bt.n == 2 and bt.mae_gain is None


def test_estimate_table_needs_min_history_and_reports_gap():
    b = Builder()
    history(b, [60, 70, 80], booked=90)
    history(b, [50, 50], surgeon="S02", start=10, booked=60)
    an = b.run()
    (e,) = an.estimates
    assert (e.surgeon, e.n, e.median, e.mean_booked, e.gap) == ("S01", 3, 70, 90, -20)


def test_estimate_table_sorted():
    b = Builder()
    history(b, [60] * 3, surgeon="S02", procedure="B")
    history(b, [60] * 3, surgeon="S01", procedure="B", start=10)
    history(b, [60] * 3, surgeon="S01", procedure="A", start=20)
    got = [(e.surgeon, e.procedure) for e in estimate_table(
        make_samples(b.cases, policy()), policy())]
    assert got == [("S01", "A"), ("S01", "B"), ("S02", "B")]


def test_estimate_table_skips_blank_surgeon_or_procedure():
    b = Builder()
    history(b, [60] * 3, surgeon="")
    history(b, [60] * 3, procedure="", start=10)
    assert b.run().estimates == []


def test_samples_skip_cases_without_actual():
    b = Builder()
    b.case(sched=("08:00", "09:00"))
    assert make_samples(b.cases, policy()) == []
