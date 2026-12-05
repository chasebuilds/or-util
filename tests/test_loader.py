from datetime import date, datetime

import pytest

from or_util.loader import (
    InputError,
    load_blocks,
    load_cases,
    load_dataset,
    load_policy,
    normalize_header,
    parse_bool,
    parse_case_type,
    parse_clock,
    parse_date,
    parse_date_strict,
    parse_positive,
    parse_time,
    parse_weekday,
)
from or_util.model import Policy

D = date(2026, 3, 2)
CASE_HEAD = "case_id,date,room,surgeon,service,procedure,case_type,scheduled_start," \
    "scheduled_end,booked_minutes,in_room,incision,close,out_of_room,cancelled,cancel_reason\n"


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


@pytest.mark.parametrize("raw,want", [
    ("2026-03-02 07:30", datetime(2026, 3, 2, 7, 30)),
    ("2026-03-02T07:30", datetime(2026, 3, 2, 7, 30)),
    ("2026-03-02 07:30:45", datetime(2026, 3, 2, 7, 30)),
    ("2026-03-02 7:05", datetime(2026, 3, 2, 7, 5)),
    ("07:30", datetime(2026, 3, 2, 7, 30)), ("7:30", datetime(2026, 3, 2, 7, 30)),
    ("00:00", datetime(2026, 3, 2, 0, 0)), ("23:59", datetime(2026, 3, 2, 23, 59)),
    ("", None), ("   ", None), (None, None),
])
def test_parse_time_ok(raw, want):
    assert parse_time(raw, D) == want


@pytest.mark.parametrize("raw", ["25:00", "12:60", "tomorrow", "2026-03-02", "2026-03-02 25:00",
                                 "2026-03-02 10:99", "7", "07-30", "2026/03/02 07:30"])
def test_parse_time_bad(raw):
    with pytest.raises(ValueError):
        parse_time(raw, D)


def test_parse_time_clock_needs_a_date():
    with pytest.raises(ValueError):
        parse_time("07:30", None)
    assert parse_time("2026-03-02 07:30", None) == datetime(2026, 3, 2, 7, 30)


@pytest.mark.parametrize("raw,want", [("07:30", 450), ("0:00", 0), ("23:59", 1439),
                                      ("15:30", 930), ("", None), (None, None)])
def test_parse_clock(raw, want):
    assert parse_clock(raw) == want


@pytest.mark.parametrize("raw", ["24:00", "7", "7:3", "ab:cd", "12:75"])
def test_parse_clock_bad(raw):
    with pytest.raises(ValueError):
        parse_clock(raw)


@pytest.mark.parametrize("raw,want", [("2026-03-02", D), ("", None), (None, None)])
def test_parse_date(raw, want):
    assert parse_date(raw) == want


@pytest.mark.parametrize("raw", ["03/02/2026", "2026-3-2", "2026-13-01", "yesterday",
                                 "2026-03-02 07:30"])
def test_parse_date_bad(raw):
    with pytest.raises(ValueError):
        parse_date(raw)


@pytest.mark.parametrize("raw,want", [
    ("elective", "elective"), ("Elective", "elective"), ("add-on", "add-on"),
    ("Add On", "add-on"), ("addon", "add-on"), ("add_on", "add-on"),
    ("emergency", "emergency"), ("EMERGENT", "emergency"), ("stat", "emergency"),
    ("emerg", "emergency"), ("scheduled", "elective")])
def test_case_type_recognized(raw, want):
    assert parse_case_type(raw) == (want, True)


@pytest.mark.parametrize("raw", ["", "  ", None])
def test_blank_case_type_is_elective_and_recognized(raw):
    assert parse_case_type(raw) == ("elective", True)


@pytest.mark.parametrize("raw", ["urgent", "semi-urgent", "TBD", "?", "other"])
def test_unknown_case_type_is_elective_but_not_recognized(raw):
    assert parse_case_type(raw) == ("elective", False)


@pytest.mark.parametrize("raw,want", [("yes", True), ("Y", True), ("TRUE", True), ("1", True),
                                      ("x", True), ("cancelled", True), ("no", False),
                                      ("N", False), ("false", False), ("0", False),
                                      ("", False), (None, False)])
def test_parse_bool(raw, want):
    assert parse_bool(raw) is want


@pytest.mark.parametrize("raw", ["maybe", "2", "cancel?"])
def test_parse_bool_bad(raw):
    with pytest.raises(ValueError):
        parse_bool(raw)


@pytest.mark.parametrize("raw,want", [("90", 90.0), ("12.5", 12.5), ("", None), (None, None)])
def test_parse_positive(raw, want):
    assert parse_positive(raw) == want


@pytest.mark.parametrize("raw", ["0", "-5", "abc", "nan", "inf"])
def test_parse_positive_bad(raw):
    with pytest.raises(ValueError):
        parse_positive(raw)


@pytest.mark.parametrize("raw,want", [("Mon", 0), ("monday", 0), ("TUE", 1), ("Wednesday", 2),
                                      ("thu", 3), ("Fri", 4), ("sat", 5), ("Sun", 6),
                                      ("", None)])
def test_parse_weekday(raw, want):
    assert parse_weekday(raw) == want


def test_parse_weekday_bad():
    with pytest.raises(ValueError):
        parse_weekday("funday")


@pytest.mark.parametrize("raw,want", [
    ("Case ID", "case_id"), ("CASE-ID", "case_id"), ("or_room", "room"), ("Attending", "surgeon"),
    ("Wheels In", "in_room"), ("Wheels-Out", "out_of_room"), ("Procedure Start", "incision"),
    ("Booked Duration", "booked_minutes"), ("Canceled", "cancelled"), ("reason", "cancel_reason"),
    ("Anesthesia", "anesthesia_type"), ("sched_start", "scheduled_start"),
    ("unknown col", "unknown_col")])
def test_case_header_aliases(raw, want):
    from or_util.loader import CASE_ALIASES

    assert normalize_header(raw, CASE_ALIASES) == want


@pytest.mark.parametrize("raw,want", [("Start Time", "start"), ("Day of Week", "weekday"),
                                      ("Block Owner", "owner"), ("Released On", "released_date"),
                                      ("Release Deadline Days", "release_days")])
def test_block_header_aliases(raw, want):
    from or_util.loader import BLOCK_ALIASES

    assert normalize_header(raw, BLOCK_ALIASES) == want


def test_load_cases_basic(tmp_path):
    p = write(tmp_path, "cases.csv", CASE_HEAD +
              "c1,2026-03-02,or1,s01,Orthopedics,Knee,elective,07:30,09:00,90,07:35,07:45,"
              "08:50,09:05,no,\n")
    (c,) = load_cases(p)
    assert (c.case_id, c.day, c.room, c.surgeon) == ("c1", D, "OR1", "S01")
    assert c.in_room == datetime(2026, 3, 2, 7, 35) and c.out_room == datetime(2026, 3, 2, 9, 5)
    assert c.booked == 90 and not c.cancelled and c.bad == () and c.row == 2


def test_load_cases_bad_cells_become_bad_not_errors(tmp_path):
    p = write(tmp_path, "cases.csv", CASE_HEAD +
              "c1,03/02/2026,OR1,S01,Ortho,Knee,elective,07:30,,abc,TBD,,,25:99,maybe,\n")
    (c,) = load_cases(p)
    assert c.day is None and c.in_room is None and c.booked is None
    assert set(c.bad) >= {"date", "booked_minutes", "in_room", "out_of_room", "cancelled"}


def test_load_cases_full_timestamps_with_unreadable_date(tmp_path):
    p = write(tmp_path, "cases.csv", CASE_HEAD +
              "c1,10/12/2026,OR1,S01,Ortho,Knee,elective,,,,2026-03-02 07:35,,,,no,\n")
    (c,) = load_cases(p)
    assert c.day is None and c.in_room == datetime(2026, 3, 2, 7, 35) and c.bad == ("date",)


def test_load_cases_skips_blank_lines_and_reads_bom(tmp_path):
    p = tmp_path / "cases.csv"
    p.write_bytes(b"\xef\xbb\xbf" + (CASE_HEAD + ",,,,,,,,,,,,,,,\nc1,2026-03-02,OR1\n").encode())
    assert [c.case_id for c in load_cases(p)] == ["c1"]


def test_load_cases_collapses_whitespace(tmp_path):
    p = write(tmp_path, "cases.csv", CASE_HEAD + "c1,2026-03-02, OR  1 ,S01,Ortho,  Knee   scope,"
              "elective,,,,,,,,no,  Patient   ill \n")
    (c,) = load_cases(p)
    assert (c.room, c.procedure, c.cancel_reason) == ("OR 1", "Knee scope", "Patient ill")


def test_load_cases_blank_id_is_an_error_with_line(tmp_path):
    p = write(tmp_path, "cases.csv", CASE_HEAD + "c1,2026-03-02,OR1\n,2026-03-02,OR1\n")
    with pytest.raises(InputError, match=r"cases.csv line 3: blank case_id"):
        load_cases(p)


@pytest.mark.parametrize("head,missing", [("case_id,date\n", "room"), ("date,room\n", "case_id"),
                                          ("case_id,room\n", "date")])
def test_load_cases_missing_required_column(tmp_path, head, missing):
    p = write(tmp_path, "cases.csv", head)
    with pytest.raises(InputError, match=missing):
        load_cases(p)


def test_load_cases_empty_file_and_missing_file(tmp_path):
    with pytest.raises(InputError, match="empty"):
        load_cases(write(tmp_path, "cases.csv", ""))
    with pytest.raises(InputError, match="not found"):
        load_cases(tmp_path / "nope.csv")


def test_load_cases_duplicate_column_after_alias(tmp_path):
    p = write(tmp_path, "cases.csv", "case_id,id,date,room\nc1,c1,2026-03-02,OR1\n")
    with pytest.raises(InputError, match="appears twice"):
        load_cases(p)


def test_load_cases_cancel_date(tmp_path):
    p = write(tmp_path, "cases.csv", "case_id,date,room,cancelled,cancel_date\n"
              "c1,2026-03-02,OR1,yes,2026-03-01\nc2,2026-03-02,OR1,yes,soon\n")
    a, b = load_cases(p)
    assert a.cancel_date == date(2026, 3, 1) and a.cancelled
    assert b.cancel_date is None and "cancel_date" in b.bad


def test_load_blocks_weekday_and_dated(tmp_path):
    p = write(tmp_path, "blocks.csv", "room,date,weekday,start,end,owner,release_days,"
              "released_date\nor1,,Mon,07:30,15:30,Orthopedics,7,\n"
              "or2,2026-03-03,,07:30,11:30,S04,7,2026-02-20\n")
    a, b = load_blocks(p)
    assert (a.room, a.weekday, a.day, a.start, a.end, a.owner) == ("OR1", 0, None, 450, 930,
                                                                  "Orthopedics")
    assert (b.day, b.released, b.release_days, b.weekday) == (date(2026, 3, 3), date(2026, 2, 20),
                                                              7, None)


def test_load_blocks_needs_date_or_weekday_column(tmp_path):
    p = write(tmp_path, "blocks.csv", "room,start,end\nOR1,07:30,15:30\n")
    with pytest.raises(InputError, match="date or weekday"):
        load_blocks(p)


@pytest.mark.parametrize("row,bad", [
    ("OR1,,Mon,07:30,07:30,X,,", "end"), ("OR1,,Mon,16:00,15:30,X,,", "end"),
    ("OR1,,Mon,7:30,abc,X,,", "end"), ("OR1,,Mon,,15:30,X,,", "start"),
    ("OR1,,,07:30,15:30,X,,", "date"), ("OR1,,Funday,07:30,15:30,X,,", "weekday"),
    ("OR1,2026-13-40,,07:30,15:30,X,,", "date"), ("OR1,,Mon,07:30,15:30,X,-2,", "release_days"),
    ("OR1,,Mon,07:30,15:30,X,soon,", "release_days"),
    ("OR1,,Mon,07:30,15:30,X,7,whenever", "released_date")])
def test_load_blocks_bad_cells(tmp_path, row, bad):
    p = write(tmp_path, "blocks.csv", "room,date,weekday,start,end,owner,release_days,"
              "released_date\n" + row + "\n")
    (b,) = load_blocks(p)
    assert bad in b.bad


def test_load_blocks_blank_room_is_an_error(tmp_path):
    p = write(tmp_path, "blocks.csv", "room,weekday,start,end\n,Mon,07:30,15:30\n")
    with pytest.raises(InputError, match="blank room"):
        load_blocks(p)


def test_policy_defaults_when_missing(tmp_path):
    assert load_policy(None) == Policy()
    assert load_policy(tmp_path / "nope.toml") == Policy()


def test_policy_full_file(tmp_path):
    p = write(tmp_path, "policy.toml", """org_name = "Test Co"
as_of = 2026-10-15
[day]
staffed_start = "08:00"
staffed_end = "16:00"
staffed_days = ["Mon", "wed"]
[blocks]
turnover_credit_minutes = 20
count_released_time = true
[starts]
grace_minutes = 10
[turnover]
cap_minutes = 90
[overtime]
include_emergency = true
[estimate]
basis = "procedure"
within_minutes = 10
min_history = 5
[flags]
min_case_minutes = 5
max_case_minutes = 500
outlier_ratio = 2.5
outlier_min_n = 6
""")
    pol = load_policy(p)
    assert pol.org_name == "Test Co" and pol.as_of == date(2026, 10, 15)
    assert (pol.staffed_start, pol.staffed_end, pol.staffed_days) == (480, 960, (0, 2))
    assert (pol.turnover_credit, pol.count_released, pol.grace_minutes) == (20, True, 10)
    assert (pol.turnover_cap, pol.overtime_emergency, pol.basis) == (90, True, "procedure")
    assert (pol.within_minutes, pol.min_history) == (10, 5)
    assert (pol.min_case_minutes, pol.max_case_minutes, pol.outlier_ratio,
            pol.outlier_min_n) == (5, 500, 2.5, 6)


@pytest.mark.parametrize("text,match", [
    ("bogus = 1\n", "unknown key"), ("[nope]\nx = 1\n", "unknown section"),
    ("[day]\nstaffed_open = \"07:00\"\n", "unknown key"),
    ("[day]\nstaffed_start = \"25:00\"\n", "not a time"),
    ("[day]\nstaffed_start = \"16:00\"\nstaffed_end = \"15:00\"\n", "after staffed_start"),
    ("[day]\nstaffed_days = []\n", "expected a list"),
    ("[day]\nstaffed_days = [\"Funday\"]\n", "not a weekday"),
    ("[blocks]\ncount_released_time = \"yes\"\n", "true or false"),
    ("[blocks]\nturnover_credit_minutes = -1\n", "between"),
    ("[starts]\ngrace_minutes = 500\n", "between"),
    ("[turnover]\ncap_minutes = 0\n", "between"),
    ("[overtime]\ninclude_emergency = 1\n", "true or false"),
    ("[estimate]\nbasis = \"clock\"\n", "must be one of"),
    ("[estimate]\nwithin_minutes = 0\n", "between"),
    ("[flags]\nmin_case_minutes = 700\nmax_case_minutes = 600\n", "below"),
    ("[flags]\noutlier_ratio = 1\n", "between"),
    ("as_of = \"soon\"\n", "not a date"), ("as_of = 2026-10-15T10:00:00\n", "date-time"),
    ("org_name = [\n", "policy.toml")])
def test_policy_errors(tmp_path, text, match):
    with pytest.raises(InputError, match=match):
        load_policy(write(tmp_path, "policy.toml", text))


def test_parse_date_strict():
    assert parse_date_strict("2026-03-02", "x") == D
    assert parse_date_strict(D, "x") == D
    for bad in ("soon", "", datetime(2026, 3, 2, 1, 0)):
        with pytest.raises(InputError):
            parse_date_strict(bad, "--as-of")


def test_load_dataset_folder_and_file(tmp_path):
    write(tmp_path, "cases.csv", CASE_HEAD + "c1,2026-03-02,OR1\n")
    write(tmp_path, "blocks.csv", "room,weekday,start,end\nOR1,Mon,07:30,15:30\n")
    write(tmp_path, "policy.toml", 'org_name = "Folder Co"\n')
    ds = load_dataset(tmp_path)
    assert len(ds.cases) == 1 and len(ds.blocks) == 1 and ds.policy.org_name == "Folder Co"
    ds2 = load_dataset(tmp_path / "cases.csv")
    assert len(ds2.blocks) == 1


def test_load_dataset_optional_files_and_explicit_paths(tmp_path):
    write(tmp_path, "cases.csv", CASE_HEAD + "c1,2026-03-02,OR1\n")
    ds = load_dataset(tmp_path)
    assert ds.blocks == [] and ds.policy == Policy()
    other = write(tmp_path, "other.toml", 'org_name = "Other"\n')
    assert load_dataset(tmp_path, policy_path=other).policy.org_name == "Other"
    with pytest.raises(InputError, match="not found"):
        load_dataset(tmp_path, policy_path=tmp_path / "missing.toml")
    with pytest.raises(InputError, match="not found"):
        load_dataset(tmp_path, blocks_path=tmp_path / "missing.csv")
    with pytest.raises(InputError, match="not found"):
        load_dataset(tmp_path / "nowhere")
