"""Plain data types shared across or_util."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
CASE_TYPES = ("elective", "add-on", "emergency")
TIME_FIELDS = ("scheduled_start", "scheduled_end", "in_room", "incision", "close", "out_of_room")
BASES = ("room", "procedure")


@dataclass(frozen=True)
class Case:
    row: int
    case_id: str
    day: date | None
    room: str = ""
    surgeon: str = ""
    service: str = ""
    procedure: str = ""
    sched_start: datetime | None = None
    sched_end: datetime | None = None
    in_room: datetime | None = None
    incision: datetime | None = None
    close: datetime | None = None
    out_room: datetime | None = None
    case_type: str = "elective"
    type_known: bool = True
    booked: float | None = None
    cancelled: bool = False
    cancel_reason: str = ""
    cancel_date: date | None = None
    anesthesia: str = ""
    bad: tuple[str, ...] = ()  # columns whose value could not be read


@dataclass(frozen=True)
class Block:
    row: int
    room: str
    day: date | None = None
    weekday: int | None = None
    start: int | None = None  # minutes after midnight
    end: int | None = None
    owner: str = ""
    release_days: int | None = None
    released: date | None = None
    bad: tuple[str, ...] = ()


@dataclass(frozen=True)
class Policy:
    org_name: str = "Synthetic Community Hospital (fictional)"
    as_of: date | None = None
    staffed_start: int = 7 * 60 + 30
    staffed_end: int = 15 * 60 + 30
    staffed_days: tuple[int, ...] = (0, 1, 2, 3, 4)
    turnover_credit: float = 30.0
    count_released: bool = False
    grace_minutes: float = 5.0
    turnover_cap: float = 120.0
    overtime_emergency: bool = False
    basis: str = "room"
    within_minutes: float = 15.0
    min_history: int = 3
    min_case_minutes: float = 10.0
    max_case_minutes: float = 600.0
    outlier_ratio: float = 3.0
    outlier_min_n: int = 8


@dataclass(frozen=True)
class Flag:
    id: str
    rule: str
    severity: str
    source: str  # "cases" or "blocks"
    row: int
    subject: str
    message: str


@dataclass(frozen=True)
class Dataset:
    cases: list[Case]
    blocks: list[Block]
    policy: Policy
