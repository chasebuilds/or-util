import csv
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from or_util import __version__
from or_util.cli import build_parser, main
from or_util.quality import RULES

ROOT = Path(__file__).resolve().parents[1]
SRC = str(ROOT / "src")
OUTPUTS = ["report.txt", "report.json", "room_summary.csv", "owner_summary.csv", "block_days.csv",
           "accuracy.csv", "estimates.csv", "cancellations.csv", "flags.csv", "cases_out.csv",
           "report.html"]


@pytest.fixture(scope="module")
def demo_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("cli") / "demo"
    assert main(["demo", str(d)]) == 0
    return d


@pytest.mark.parametrize("name", ["cases.csv", "blocks.csv", "policy.toml"])
def test_demo_writes_inputs(demo_dir, name):
    assert (demo_dir / name).is_file()


@pytest.mark.parametrize("name", OUTPUTS)
def test_demo_writes_reports(demo_dir, name):
    assert (demo_dir / "out" / name).is_file()


def test_demo_message(tmp_path, capsys):
    assert main(["demo", str(tmp_path / "d")]) == 0
    out = capsys.readouterr().out
    assert "3 input files and 11 reports" in out and "no real patients" in out


def test_demo_refuses_non_empty_dir(demo_dir, capsys):
    assert main(["demo", str(demo_dir)]) == 2
    assert "not empty" in capsys.readouterr().err


def test_demo_force(tmp_path):
    (tmp_path / "keep.txt").write_text("x")
    assert main(["demo", str(tmp_path)]) == 2
    assert main(["demo", str(tmp_path), "--force"]) == 0


def test_demo_seed_changes_data(tmp_path):
    assert main(["demo", str(tmp_path / "a")]) == 0
    assert main(["demo", str(tmp_path / "b"), "--seed", "5"]) == 0
    assert (tmp_path / "a" / "cases.csv").read_bytes() != (
        tmp_path / "b" / "cases.csv").read_bytes()


def test_report_text_to_stdout(demo_dir, capsys):
    assert main(["report", str(demo_dir)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("or-util report:") and "Summary" in out


@pytest.mark.parametrize("fmt,check", [
    ("json", lambda t: json.loads(t)["totals"]["cases_read"] > 900),
    ("csv", lambda t: t.splitlines()[0].startswith("room,room_days")),
    ("html", lambda t: t.startswith("<!doctype html>")),
    ("text", lambda t: "Rooms (" in t)])
def test_report_formats(demo_dir, capsys, fmt, check):
    assert main(["report", str(demo_dir), "--format", fmt]) == 0
    assert check(capsys.readouterr().out)


def test_report_writes_file_as_utf8_with_lf(demo_dir, tmp_path):
    out = tmp_path / "r.txt"
    assert main(["report", str(demo_dir), "-o", str(out)]) == 0
    assert b"\r" not in out.read_bytes()


def test_report_limit(demo_dir, capsys):
    main(["report", str(demo_dir), "--limit", "3"])
    assert "showing 3" in capsys.readouterr().out
    main(["report", str(demo_dir), "--limit", "0"])
    assert "showing 40" in capsys.readouterr().out


def test_flags_command_filters_rule(demo_dir, capsys):
    assert main(["flags", str(demo_dir), "--rule", "or002"]) == 0
    lines = [ln for ln in capsys.readouterr().out.splitlines() if "OR002-" in ln]
    assert len(lines) == 3


def test_flags_json_and_csv(demo_dir, capsys):
    main(["flags", str(demo_dir), "--format", "json"])
    data = json.loads(capsys.readouterr().out)
    assert {d["rule"] for d in data} == set(RULES)
    main(["flags", str(demo_dir), "--format", "csv", "--rule", "OR009"])
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert len(rows) == 5


def test_flags_none(demo_dir, capsys):
    main(["flags", str(demo_dir), "--rule", "OR999"])
    assert capsys.readouterr().out == "No flags.\n"


def test_cases_command(demo_dir, capsys):
    assert main(["cases", str(demo_dir)]) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert len(rows) == 1033 and {r["status"] for r in rows} >= {"counted", "left out"}


def test_blocks_command(demo_dir, capsys):
    assert main(["blocks", str(demo_dir)]) == 0
    assert capsys.readouterr().out.startswith("owner,block_days")
    assert main(["blocks", str(demo_dir), "--by-day"]) == 0
    assert capsys.readouterr().out.startswith("room,date,start")


def test_estimates_command(demo_dir, capsys):
    assert main(["estimates", str(demo_dir)]) == 0
    assert "back-tested" in capsys.readouterr().out
    assert main(["estimates", str(demo_dir), "--format", "csv"]) == 0
    assert capsys.readouterr().out.startswith("surgeon,procedure")


def test_overrides_change_the_numbers(demo_dir, capsys):
    main(["report", str(demo_dir), "--format", "json"])
    base = json.loads(capsys.readouterr().out)
    main(["report", str(demo_dir), "--format", "json", "--grace", "30"])
    loose = json.loads(capsys.readouterr().out)
    assert loose["first_case"][-1]["rate"] > base["first_case"][-1]["rate"]
    main(["report", str(demo_dir), "--format", "json", "--turnover-credit", "0"])
    nocredit = json.loads(capsys.readouterr().out)
    assert nocredit["blocks"]["overall"]["utilization"] < base["blocks"]["overall"]["utilization"]
    main(["report", str(demo_dir), "--format", "json", "--turnover-cap", "60"])
    capped = json.loads(capsys.readouterr().out)
    assert capped["turnover"]["overall"]["n"] < base["turnover"]["overall"]["n"]
    main(["report", str(demo_dir), "--format", "json", "--basis", "procedure"])
    proc = json.loads(capsys.readouterr().out)
    assert proc["policy"]["basis"] == "procedure"


@pytest.mark.parametrize("args", [["--grace", "-1"], ["--grace", "500"],
                                  ["--turnover-credit", "999"], ["--turnover-cap", "0"]])
def test_bad_overrides_exit_2(demo_dir, capsys, args):
    assert main(["report", str(demo_dir), *args]) == 2
    assert "must be between" in capsys.readouterr().err


def test_as_of_changes_future_check(demo_dir, capsys):
    main(["flags", str(demo_dir), "--as-of", "2026-09-01", "--rule", "OR010", "--format", "json"])
    early = json.loads(capsys.readouterr().out)
    assert len(early) > 3
    assert main(["flags", str(demo_dir), "--as-of", "soon"]) == 2


def test_missing_folder_and_file_exit_2(tmp_path, capsys):
    assert main(["report", str(tmp_path / "nowhere")]) == 2
    assert "not found" in capsys.readouterr().err
    assert main(["report", str(tmp_path)]) == 2
    assert "cases.csv" in capsys.readouterr().err


def test_custom_policy_and_blocks_paths(demo_dir, tmp_path, capsys):
    pol = tmp_path / "p.toml"
    pol.write_text('org_name = "Custom Org"\n', encoding="utf-8")
    assert main(["report", str(demo_dir), "--policy", str(pol), "--as-of", "2026-10-15"]) == 0
    assert "Custom Org" in capsys.readouterr().out
    assert main(["report", str(demo_dir), "--blocks", str(tmp_path / "none.csv")]) == 2


def test_cases_file_path_works(demo_dir, capsys):
    assert main(["report", str(demo_dir / "cases.csv")]) == 0
    assert "or-util report" in capsys.readouterr().out


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0 and __version__ in capsys.readouterr().out


def test_no_command_is_an_error():
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 2


@pytest.mark.parametrize("cmd", ["report", "flags", "cases", "blocks", "estimates", "demo"])
def test_every_command_has_help(cmd):
    with pytest.raises(SystemExit) as e:
        build_parser().parse_args([cmd, "--help"])
    assert e.value.code == 0


def test_module_entry_point_runs(demo_dir):
    env = {**os.environ, "PYTHONPATH": SRC}
    r = subprocess.run([sys.executable, "-m", "or_util", "flags", str(demo_dir), "--rule",
                        "OR007"], capture_output=True, text=True, env=env, check=False)
    assert r.returncode == 0 and "OR007-001" in r.stdout


def test_exit_code_2_on_bad_input_via_subprocess(tmp_path):
    env = {**os.environ, "PYTHONPATH": SRC}
    r = subprocess.run([sys.executable, "-m", "or_util", "report", str(tmp_path)],
                       capture_output=True, text=True, env=env, check=False)
    assert r.returncode == 2 and r.stderr.startswith("error:")


def test_bad_row_never_stops_the_run(tmp_path, capsys):
    (tmp_path / "cases.csv").write_text(
        "case_id,date,room,in_room\nA,2026-03-02,OR1,garbage\nB,03/02/2026,OR1,\n",
        encoding="utf-8")
    assert main(["flags", str(tmp_path), "--as-of", "2026-12-01"]) == 0
    assert "OR011" in capsys.readouterr().out
