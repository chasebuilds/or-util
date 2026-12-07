# or-util

[![ci](https://github.com/chasebuilds/or-util/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/or-util/actions) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![license MIT](https://img.shields.io/badge/license-MIT-green)

Operating room (perioperative) analytics for hospital analysts. Feed it a CSV of OR cases and,
optionally, a block schedule. It reports block utilization (in-block minutes plus a turnover
credit over allocated block minutes, with released and unreleased blocks counted separately),
raw room utilization over the staffed day, first-case on-time starts, turnover time, overtime
past the staffed end, same-day cancellations by reason, and how close booked case durations are
to what happened (bias, mean absolute error and the share within 15 minutes) by surgeon and
procedure. It also builds a simple better estimate, the median of earlier cases for the same
surgeon and procedure (falling back to the service), and back-tests it against the booked
durations. It flags rows that look wrong so you can review them before you trust a number.

**Who it's for:** perioperative services leaders and OR analysts who need to see how block time, room time and case-duration estimates are being used.

**All data in this repository is synthetic.** The demo cases are produced by a seeded
generator in the repo. They describe no real patient, hospital or health system, and no
protected health information (PHI) is used, stored or needed. Surgeons are fictional codes
(S01, S02, ...), cases have no patient fields at all, and the case ids are made-up counters. Do
not put real patient data into the demo folders, an issue or a pull request.

![Overview of the OR utilization report, light theme](docs/overview-light.png)

![Block time by owner and by room, dark theme](docs/blocks-dark.png)

[Live example report](https://chasebuilds.github.io/or-util/example-report.html) (the committed demo, rendered from synthetic data).

## What it answers

Numbers below are from the committed synthetic demo.

- How much of the staffed day are rooms in use? Room utilization 45.2% (OR2 highest at 57.6%, OR6 lowest at 32.1%).
- How much allocated block time gets used? Block utilization 60.9% (1,091.9 of 1,792.0 allocated hours used).
- Do first cases start on time? 85.0% (198 of 233) within a 5 minute grace.
- How long are turnovers, and how much overtime is there? Median turnover 35.0 min; 1,557 overtime minutes on 26 room-days.
- How often are cases cancelled the same day? 6.2% (56 of 896).
- Are booked durations close? 57% within 15 minutes; a simple better estimate changes mean absolute error by -23.1%.

- Stdlib only at runtime (Python 3.11+). No numpy, no pandas.
- Outputs: text, JSON, CSV, and a self-contained HTML report (no CDN, no external assets).
- Rules are labelled `OR001` to `OR012` so a flag can be cited, filtered and tracked.
- Measures are modeled on common perioperative measures (block utilization, first-case on-time
  start, turnover, same-day cancellation). Every definition is configurable and none is an
  official standard or a claim of compliance with any program.
- Related: [bed-census](https://github.com/chasebuilds/bed-census), an inpatient bed census
  analyzer, [ed-flow](https://github.com/chasebuilds/ed-flow), an emergency department
  throughput analyzer, and [readmit-lab](https://github.com/chasebuilds/readmit-lab), a hospital
  readmissions analyzer, all built the same way.

## Quickstart

```sh
git clone https://github.com/chasebuilds/or-util
cd or-util
python -m pip install .

or-util demo demo-data                        # writes synthetic inputs + every report
or-util report demo-data                      # text report to stdout
or-util report demo-data --format html -o report.html
or-util report demo-data --format json -o report.json
or-util report demo-data --format csv -o room_summary.csv
or-util flags demo-data --rule OR002          # data-quality flags, one rule
or-util cases demo-data -o cases_out.csv      # one row per case: status, error, rules
or-util blocks demo-data                      # block utilization by owner
or-util blocks demo-data --by-day             # one row per block day
or-util estimates demo-data                   # better estimate per surgeon and procedure
or-util report demo-data --grace 10 --turnover-credit 15   # change a definition
```

`--as-of YYYY-MM-DD` sets the date the future-date check (OR010) uses (default: `as_of` in the
policy file, else today). `--policy PATH` and `--blocks PATH` point at other files. `--grace`,
`--turnover-credit`, `--turnover-cap` and `--basis` override the policy for one run. Exit code 2
means bad input, and the message names the file and line.

The committed demo lives in [examples/demo](examples/demo) (inputs) and
[examples/demo/out](examples/demo/out) (every report). The HTML report is
[docs/example-report.html](docs/example-report.html).

## Input schema

One folder per dataset (or point at a cases CSV file).

| File | Columns | Notes |
|---|---|---|
| `cases.csv` | `case_id, date, room, surgeon, service, procedure, case_type, scheduled_start, scheduled_end, booked_minutes, in_room, incision, close, out_of_room, cancelled, cancel_reason, cancel_date, anesthesia_type` | `case_id`, `date` and `room` must exist as columns; the rest are optional. `cancel_date` and `anesthesia_type` are carried, and `cancel_date` is used only to tell an earlier cancel from a same-day one. |
| `blocks.csv` | `room, date, weekday, start, end, owner, release_days, released_date` | Optional. `room`, `start` and `end` plus a `date` or `weekday` column are required. `owner` is a service or a surgeon code. |
| `policy.toml` | see below | Optional; defaults shown below. |

Times are `YYYY-MM-DD HH:MM` (seconds and a `T` separator also work), or `HH:MM` on the case
date. `date` is `YYYY-MM-DD`. `case_type` is `elective`, `add-on` or `emergency` (a blank value
means elective; `addon`, `emergent` and `stat` are mapped). `cancelled` is `yes` or `no`. A
case's booked duration is `booked_minutes`, or the scheduled slot length when that is blank.
Block `start` and `end` are `HH:MM`. A block row with a `date` is that day only; a row with a
`weekday` (`Mon` to `Sun`) repeats every week, and a dated row replaces a weekday row for the
same room that overlaps it in time. `release_days` is the release deadline (days before the
block date) and `released_date` is when the owner gave the time back; a blank `released_date`
means the block was not released. Header matching ignores case and punctuation.

A bad value in a row (a time that does not parse, an unknown case type) never stops the run: it
becomes a flag. Only a missing file, a missing required column or a blank `case_id` raises an
error.

## Policy file

```toml
org_name = "Synthetic Community Hospital (fictional)"
as_of = 2026-10-15             # future-date check (OR010) uses this; omit to use today

[day]
staffed_start = "07:30"        # staffed day for room utilization, overtime and OR008
staffed_end = "15:30"
staffed_days = ["Mon", "Tue", "Wed", "Thu", "Fri"]

[blocks]
turnover_credit_minutes = 30   # credit for the gap before the next case in the block
count_released_time = false    # time released before the deadline stays out of the denominator

[starts]
grace_minutes = 5              # first case is on time when in-room is within this of schedule

[turnover]
cap_minutes = 120              # wheels-out to wheels-in gaps over this are left out

[overtime]
include_emergency = false      # emergency cases do not count as overtime

[estimate]
basis = "room"                 # "room" = in-room to out-of-room, "procedure" = incision to close
within_minutes = 15            # a case is accurate when within this many minutes
min_history = 3                # earlier cases needed before a history median is used

[flags]
min_case_minutes = 10          # OR006: duration floor
max_case_minutes = 600         # OR006: duration ceiling
outlier_ratio = 3.0            # OR006: over this many times, or under 1/this of, the median
outlier_min_n = 8              # OR006: cases of a procedure needed for the median check
```

Unknown keys are errors, so a typo does not silently do nothing.

## How the metrics are built

1. **Which cases count.** A row is left out of everything when it has no usable date, repeats an
   earlier case id (OR009) or is dated after the as-of date (OR010). A row with times out of
   order (OR001) or a cancelled row with an in-room time (OR005) stays in the counts but is left
   out of the timing measures. A row that is missing a time simply has no value for the
   measures that need it.
2. **Block days.** Each block row becomes one block day per date (weekday rows repeat across
   the dates in the data). Allocated minutes are the block length. Only completed cases of the
   block owner (the owner matches the case service or surgeon) are counted as used.
3. **Block utilization.** In-block minutes are the in-room minutes of the owner's cases that
   fall inside the block. The turnover credit adds, for each owner case that ends inside the
   block and is followed by another case of the owner that starts inside it, the smaller of the
   credit (default 30 minutes), the actual gap and the time left in the block. A gap before
   another service's case earns no credit. Used minutes are capped
   at the allocated minutes, and utilization is used over allocated.
4. **Released and unreleased.** A block with a `released_date` is released; it is on time when
   the date is at least `release_days` before the block date, otherwise late. Blocks released
   on time (or released with no `release_days`) are left out of the utilization denominator
   unless `count_released_time` is true. A late release stays in the denominator, so giving
   time back after the deadline does not raise the owner's utilization.
   An unreleased block with no in-room minutes from anyone is counted as an empty unreleased
   block. Block rows with no owner are counted and flagged (OR007) but not scored.
5. **Room utilization.** In-room minutes inside the staffed day (default 07:30 to 15:30, Monday
   to Friday) over staffed minutes, for every room-day that had a completed case or a block. When
   cases overlap in one room (OR002) a minute is counted once. Cases running past the staffed
   end count only up to it; the rest is overtime.
6. **First-case on-time start.** The first elective case of each staffed room-day by scheduled
   start (cancelled rows skipped). If that case has no in-room time the room-day is left out
   rather than scoring the second case as first. It is on time when in-room is no later than
   the scheduled start plus the grace minutes (default 5); equal to the limit is on time.
7. **Turnover.** Wheels-out to the next wheels-in in the same room on the same day, for every
   case type. Gaps over the cap (default 120 minutes) are left out and counted; a gap of exactly
   the cap is kept. Overlapping cases give a negative gap, which is left out and counted (see
   OR002). Mean, median and 90th percentile (linear interpolation, the common "type 7" rule).
8. **Overtime.** In-room minutes after the staffed end on a staffed day (overlapping cases
   counted once). Emergency cases are left out unless `include_emergency` is true. Reported
   per room as room-days over, total minutes and the largest day.
9. **Same-day cancellations.** Elective and add-on rows that day. A cancelled row is a same-day
   cancel unless its `cancel_date` is before the surgery date, in which case it is counted
   separately and leaves the denominator. The rate is same-day cancels over booked cases, with a
   table by reason (a blank reason reads "(no reason given)") and by service.
10. **Duration accuracy.** Actual is in-room to out-of-room (`basis = "room"`) or incision to
    close (`basis = "procedure"`). Error is actual minus booked, so a positive bias means cases
    run long. MAE is the mean absolute error. Within is the share of cases whose absolute error
    is at most `within_minutes` (default 15, inclusive). Grouped by surgeon and by procedure.

## Better estimate (planning support)

This is **planning support, not a validated model.** It is the simplest estimate that uses
history, meant to show how far booked durations sit from what usually happens.

- **Estimate.** The median actual duration of earlier cases for the same surgeon and procedure.
  When that group has fewer than `min_history` cases (default 3), the same service and
  procedure; when that is also short, the whole service. A case with none of these has no
  estimate.
- **Back-test.** Cases are walked in date order. Each case is estimated from cases on earlier
  days only (never the same day), and the estimate and the booked duration are scored against
  the actual on the same cases. The report shows both, with bias, MAE and within, and how many
  estimates came from each level.
- **Table.** `or-util estimates` lists the estimate to use next for every surgeon and
  procedure with at least `min_history` cases, beside the mean booked minutes.

## Flags

| Rule | Flag | Severity | Case left out? |
|---|---|---|---|
| OR001 | Times out of order | error | yes |
| OR002 | Cases overlap in one room | warning | no |
| OR003 | Surgeon in two rooms at once | warning | no |
| OR004 | Times missing for a completed case | error | no |
| OR005 | Cancelled case has an in-room time | error | yes |
| OR006 | Case duration outlier | warning | no |
| OR007 | Block has no owner | warning | no |
| OR008 | Outside staffed hours, no emergency flag | warning | no |
| OR009 | Duplicate case id | warning | yes |
| OR010 | Date after the as-of date | error | yes |
| OR011 | Value could not be read | error | no |
| OR012 | Case type not recognized | warning | no |

A flag says "review this". It does not say the data is wrong. Each flag has an id such as
`OR002-002`, the file and line, the case id (or block) and a message. A case left out is
dropped from the measures, or from the timing measures for OR001 and OR005; the others are
kept and only flagged. OR004 flags a completed case that lacks a time, OR006 a duration under
the floor or over the ceiling or far from the median of the same procedure, OR008 a case that
is in the room outside the staffed day when it is not marked emergency, and OR011 a value that
could not be read (a case with no readable date is left out).

## Hand-worked examples

These are asserted by `tests/test_readme.py`.

**Block utilization.** A block runs 07:30 to 15:30 (480 minutes). The owner's cases are in the
room 07:35 to 09:05, 09:35 to 11:05 and 11:35 to 13:35: 300 in-block minutes. The first two
cases are each followed by a 30-minute gap, so the credit is 30 + 30 = 60 and the used minutes
are 360. 360 / 480 = **75.0%**. With a 20-minute gap the credit is 20, not 30.

**First-case start.** A first case scheduled for 07:30 with a 5-minute grace is on time at
07:35 and late at 07:36 (6 minutes).

**Turnover.** A case out at 10:00 and the next in at 10:35 is **35** minutes. A 130-minute gap
is over the 120-minute cap and is left out; a gap of exactly 120 is kept.

**Overtime.** A case in the room from 14:50 to 16:10 with the staffed day ending at 15:30
adds **40** minutes of overtime.

**Same-day cancellations.** 2 same-day cancels among 40 elective and add-on rows is
**5.0%**. A row cancelled the day before leaves the denominator.

**Duration accuracy.** Booked 60, 90 and 120 minutes against actual 75, 85 and 150 gives errors
+15, -5 and +30: bias **+13.3**, MAE **16.7** and **2 of 3** cases within 15 minutes.

**Better estimate.** A surgeon's three earlier cases of one procedure took 70, 80 and 120
minutes, so the estimate is the median, **80**. A case booked for 60 that took 85 is 25 minutes
off as booked and 5 minutes off with the estimate.

**Demo totals.** 198 of 233 first cases started on time, **85.0%**. 56 of 896 booked cases were
cancelled the same day, **6.2%**. Over 941 back-tested cases the booked durations have a mean
absolute error of **18.4** minutes and the better estimate **14.2** minutes.

## Sample output

`or-util report examples/demo` (first lines):

<!-- sample-start -->
```text
or-util report: Synthetic Community Hospital (fictional)
As of 2026-10-15. Window 2026-08-03 to 2026-10-11. Staffed day 07:30 to 15:30. Times in minutes.
Synthetic data only. Flags are for review. Measures are modeled on common perioperative measures with configurable definitions; this is not an official standard.

Summary
  Cases read / used                        1,033 / 1,025
  Cases with in-room times                 961
  Block days                               260 (233 counted)
  Room utilization (staffed day)           45.2%
  Block utilization                        60.9%
  First-case on-time starts (grace 5 min)  85.0% (198 of 233)
  Turnover, median                         35.0 min (n 591)
  Overtime past staffed end                1,557 min on 26 room-days
  Same-day cancellation rate               6.2% (56 of 896)
  Booked duration within 15 min            57%
  Data-quality flags                       40 (18 error, 22 warning)

Rooms (utilization = in-room minutes inside the staffed day / staffed minutes; OT = overtime)
  Room       Room-days  Cases  Utilization  First cases  On time  Turnover med  OT days  OT min
  OR1               50    117        44.4%           46    84.8%          38.0        1     271
  OR2               50    148        57.6%           46    91.3%          34.0        9     461
  OR3               50    136        37.5%           46    84.8%          36.0        0       0
  OR4               50    205        54.5%           48    87.5%          32.0        9     623
  OR5               50    175        45.2%           47    76.6%          35.0        0       0
  OR6               50    141        32.1%            0        -          40.0        7     202
  All rooms        300    922        45.2%          233    85.0%          35.0       26   1,557
```
<!-- sample-end -->

## Development

```sh
python -m pip install -e ".[dev]"
ruff check .
python -m pytest
```

The demo is deterministic (`random.Random(20261215)`); a test regenerates it and compares it
byte for byte with `examples/` and `docs/example-report.html`. The generator simulates blocks,
surgeons, rooms and clocks, then damages a known number of rows on purpose so every flag rule
has something to find, and a test checks that each rule fires exactly that many times.

## Honest limits

- **Synthetic data only.** Every case, surgeon and number here is invented. The generator
  plants known patterns (one surgeon books short and runs long, one books long, one often
  starts late), so the demo results show that the pipeline can find them, not anything about
  real operating rooms.
- **Not an official standard.** Measure names follow common perioperative usage but are not
  official specifications; nothing here claims compliance with any program or standard.
- **Planning support only.** The better estimate is a median of history with a back-test. It is
  not a scheduling standard, a staffing recommendation or a validated model.
- **Not clinically validated.** Flags and signals are prompts for review, not findings about
  quality of care.
- **Definitions matter.** Block ownership, the turnover credit, the grace period and the staffed
  day differ between hospitals; set them in the policy file before comparing numbers.
- **Data you bring is your responsibility.** If you run this on real data, handle it under your
  organization's privacy rules; the tool does not de-identify anything.
- Not affiliated with any health system.
- Not medical, legal or compliance advice.

## License

MIT. See [LICENSE](LICENSE).
