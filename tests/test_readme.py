"""README claims are backed by real output: hand-worked numbers, sample block, links."""

import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from helpers import D0, Builder, hm, policy

from or_util.analysis import analyze
from or_util.cli import build_parser
from or_util.loader import load_dataset
from or_util.model import Policy
from or_util.quality import LEFT_OUT_RULES, RULES
from or_util.reports import to_text

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
FLAT = " ".join(README.split())

ALLOWED_URLS: set[str] = set()
ALLOWED_PREFIXES = ("https://github.com/chasebuilds/", "https://img.shields.io/",
                    "https://chasebuilds.github.io/")


@pytest.fixture(scope="module")
def demo():
    ds = load_dataset(ROOT / "examples" / "demo")
    return analyze(ds, ds.policy.as_of)


def test_first_line():
    assert README.splitlines()[0] == "# or-util"


@pytest.mark.parametrize("heading", [
    "## Quickstart", "## Input schema", "## Policy file", "## How the metrics are built",
    "## Better estimate (planning support)", "## Flags", "## Hand-worked examples",
    "## Sample output", "## Development", "## Honest limits", "## License"])
def test_sections_present(heading):
    assert f"\n{heading}\n" in README


@pytest.mark.parametrize("name", ["bed-census", "ed-flow", "readmit-lab"])
def test_related_line_links_sibling_repos(name):
    assert f"[{name}](https://github.com/chasebuilds/{name})" in README
    assert "- Related: " in README


def test_block_utilization_example():
    b = Builder()
    b.block()
    b.case(io=("07:35", "09:05"))
    b.case(io=("09:35", "11:05"))
    b.case(io=("11:35", "13:35"))
    (d,) = b.run().block_days
    assert (d.in_block, d.credit, d.used, d.allocated) == (300, 60, 360, 480)
    assert d.used / d.allocated == 0.75
    for s in ("07:35 to 09:05, 09:35 to 11:05 and 11:35 to 13:35", "300 in-block minutes",
              "30 + 30 = 60", "360 / 480 = **75.0%**", "With a 20-minute gap the credit is 20"):
        assert s in FLAT, s
    b2 = Builder()
    b2.block()
    b2.case(io=("08:00", "09:00"))
    b2.case(io=("09:20", "10:00"))
    assert b2.run().block_days[0].credit == 20


@pytest.mark.parametrize("in_room,on_time", [("07:35", True), ("07:36", False)])
def test_first_case_example(in_room, on_time):
    b = Builder()
    b.case(sched=("07:30", "09:00"), in_room=hm(in_room), out_room=hm("09:00"))
    assert (b.run().first_all.on_time == 1) is on_time
    assert "on time at 07:35 and late at 07:36 (6 minutes)" in FLAT


def test_turnover_example():
    b = Builder()
    b.case(io=("08:00", "10:00"))
    b.case(io=("10:35", "12:00"))
    assert b.run().turnover.overall.mean == 35
    for gap, kept in ((130, False), (120, True)):
        b2 = Builder()
        b2.case(io=("07:00", "08:00"))
        s = hm("08:00") + timedelta(minutes=gap)
        b2.case(in_room=s, out_room=s + timedelta(minutes=30))
        assert (b2.run().turnover.overall.n == 1) is kept
    assert "is **35** minutes" in FLAT and "a gap of exactly 120 is kept" in FLAT


def test_overtime_example():
    b = Builder()
    b.case(io=("14:50", "16:10"))
    assert b.run().overtime_all.total_minutes == 40
    assert "adds **40** minutes of overtime" in FLAT


def test_cancellation_example():
    b = Builder()
    for i in range(37):
        b.case(f"A{i}", room=f"R{i}", surgeon=f"S{i}")
    b.case("X1", cancelled=True, room="RA", surgeon="SA")
    b.case("X2", cancelled=True, room="RB", surgeon="SB")
    b.case("X3", cancelled=True, cancel_date=D0 - timedelta(days=1), room="RC", surgeon="SC")
    b.case("X4", ctype="emergency", room="RD", surgeon="SD")
    c = b.run().cancel
    assert (c.same_day, c.booked, c.earlier) == (2, 39, 1)
    b2 = Builder()
    for i in range(38):
        b2.case(f"A{i}", room=f"R{i}", surgeon=f"S{i}")
    b2.case("X1", cancelled=True, room="RA", surgeon="SA")
    b2.case("X2", cancelled=True, room="RB", surgeon="SB")
    assert b2.run().cancel.rate == 0.05
    assert "2 same-day cancels among 40 elective and add-on rows is\n**5.0%**" in README


def test_accuracy_example():
    b = Builder()
    for i, (bk, act) in enumerate(((60, 75), (90, 85), (120, 150))):
        s = hm("07:00") + timedelta(hours=4 * i)
        b.case(booked=bk, in_room=s, out_room=s + timedelta(minutes=act), room=f"R{i}",
               surgeon=f"S{i}")
    a = b.run().accuracy_all
    assert round(a.bias, 1) == 13.3 and round(a.mae, 1) == 16.7 and a.within == pytest.approx(2 / 3)
    for s in ("+15, -5 and +30", "bias **+13.3**", "MAE **16.7**", "**2 of 3** cases within 15"):
        assert s in FLAT, s


def test_better_estimate_example():
    b = Builder()
    for i, m in enumerate((70, 80, 120)):
        day = D0 + timedelta(days=i)
        b.case(day=day, in_room=hm("08:00", day), out_room=hm("08:00", day) + timedelta(
            minutes=m))
    day = D0 + timedelta(days=3)
    b.case(day=day, booked=60, in_room=hm("08:00", day), out_room=hm("09:25", day))
    bt = b.run().backtest
    assert (bt.booked.mae, bt.model.mae) == (25, 5)
    b3 = Builder()
    for i, m in enumerate((70, 80, 120)):
        day = D0 + timedelta(days=i)
        b3.case(day=day, in_room=hm("08:00", day), out_room=hm("08:00", day) + timedelta(
            minutes=m))
    assert b3.run().estimates[0].median == 80
    for s in ("70, 80 and 120 minutes", "the median, **80**", "25 minutes off as booked and 5"):
        assert s in FLAT, s


def test_demo_totals(demo):
    f, c, bt = demo.first_all, demo.cancel, demo.backtest
    assert (f.on_time, f.n) == (199, 235) and round(100 * f.rate, 1) == 84.7
    assert (c.same_day, c.booked) == (56, 896) and f"{100 * c.rate:.1f}" == "6.2"
    assert bt.n == 941 and round(bt.booked.mae, 1) == 18.4 and round(bt.model.mae, 1) == 14.2
    for s in ("199 of 235 first cases started on time, **84.7%**",
              "56 of 896 booked cases were cancelled the same day, **6.2%**",
              "Over 941 back-tested cases", "**18.4** minutes", "**14.2** minutes"):
        assert s in FLAT, s


def test_sample_output_matches_real_report(demo):
    m = re.search(r"<!-- sample-start -->\n```text\n(.*?)```\n<!-- sample-end -->", README, re.S)
    assert m, "sample block missing"
    assert to_text(demo).startswith(m.group(1))


def test_policy_block_matches_demo_policy():
    text = (ROOT / "examples" / "demo" / "policy.toml").read_text(encoding="utf-8")
    block = re.search(r"## Policy file\n\n```toml\n(.*?)```", README, re.S).group(1)
    assert block == text


@pytest.mark.parametrize("rule", list(RULES))
def test_flag_table_lists_every_rule_with_the_right_severity(rule):
    title, sev = RULES[rule]
    m = re.search(rf"\| {rule} \| (.*?) \| (error|warning) \| (yes|no) \|", README)
    assert m and m.group(1) == title and m.group(2) == sev
    assert m.group(3) == ("yes" if rule in LEFT_OUT_RULES else "no")


def test_rule_range_stated():
    assert "`OR001` to `OR012`" in README and len(RULES) == 12


def test_urls_are_allowlisted():
    urls = re.findall(r"https?://[^\s)\]>\"'`]+", README)
    assert urls
    for url in urls:
        assert url in ALLOWED_URLS or url.startswith(ALLOWED_PREFIXES), url


def test_quickstart_commands_exist():
    parser = build_parser()
    cmds = set(parser._subparsers._group_actions[0].choices)
    used = set(re.findall(r"^or-util (\w+)", README, re.M))
    assert used and used <= cmds and {"report", "flags", "cases", "blocks", "estimates",
                                      "demo"} <= used


@pytest.mark.parametrize("phrase", [
    "synthetic data only", "not an official standard", "not clinically validated",
    "planning support only", "not a scheduling standard", "not affiliated",
    "not medical, legal or compliance advice", "validated model"])
def test_honest_limits_content(phrase):
    limits = " ".join(README.split("## Honest limits")[1].split("## License")[0].lower().split())
    assert phrase in limits


def test_planning_support_stated_in_estimate_section():
    sec = " ".join(README.split("## Better estimate (planning")[1].split("## Flags")[0]
                   .lower().split())
    assert "planning support, not a validated model" in sec


def test_synthetic_and_no_phi_stated():
    assert "All data in this repository is synthetic" in FLAT
    assert "no real patient" in FLAT.lower() and "protected health information (PHI)" in FLAT
    assert "Surgeons are fictional codes" in FLAT


def test_modeled_on_common_measures_not_official():
    assert "modeled on common perioperative measures" in FLAT.lower()
    assert "none is an official standard" in FLAT


@pytest.mark.parametrize("word", ["hometown", "my school", "university", "college", "my family",
                                  "athlet", "varsity"])
def test_no_personal_context_in_readme(word):
    assert word not in README.lower()


def test_relative_links_resolve():
    for target in re.findall(r"\]\(([^)#:]+)\)", README):
        assert (ROOT / target).exists(), target


def test_readme_defaults_match_policy_defaults():
    d = Policy()
    assert (d.staffed_start, d.staffed_end, d.turnover_credit, d.grace_minutes) == (
        450, 930, 30, 5)
    assert (d.turnover_cap, d.within_minutes, d.min_history, d.min_case_minutes,
            d.max_case_minutes, d.outlier_ratio, d.outlier_min_n) == (120, 15, 3, 10, 600, 3.0, 8)
    for s in ('staffed_start = "07:30"', 'staffed_end = "15:30"', "turnover_credit_minutes = 30",
              "grace_minutes = 5", "cap_minutes = 120", "within_minutes = 15",
              "min_history = 3", "min_case_minutes = 10", "max_case_minutes = 600",
              "outlier_ratio = 3.0", "outlier_min_n = 8", "count_released_time = false",
              "include_emergency = false", 'basis = "room"'):
        assert s in README


def test_wording_uses_flags_and_review():
    assert "flag" in README.lower() and "review" in README.lower()


def test_policy_override_changes_hand_example():
    b = Builder()
    b.block()
    b.case(io=("07:35", "09:05"))
    b.case(io=("09:35", "11:05"))
    (d,) = b.run(policy(turnover_credit=0)).block_days
    assert d.used == 180 and date(2026, 3, 2) == D0
