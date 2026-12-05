"""Case-duration estimate accuracy and a simple better estimate with a back-test."""

from __future__ import annotations

from bisect import insort
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime

from or_util.model import Case, Policy
from or_util.stats import mean, median
from or_util.timing import actual_minutes, booked_minutes

BASIS_LEVELS = ("surgeon+procedure", "service+procedure", "service")


@dataclass(frozen=True)
class Sample:
    case: Case
    booked: float | None
    actual: float


@dataclass(frozen=True)
class Accuracy:
    key: str
    n: int
    mean_booked: float | None
    mean_actual: float | None
    bias: float | None  # mean of actual minus predicted: positive means cases ran long
    mae: float | None
    within: float | None  # share of cases within the tolerance


@dataclass(frozen=True)
class Estimate:
    surgeon: str
    procedure: str
    service: str
    n: int
    median: float
    mean_booked: float | None
    gap: float | None  # median actual minus mean booked


@dataclass(frozen=True)
class BackTest:
    n: int
    no_history: int
    booked: Accuracy
    model: Accuracy
    mae_gain: float | None  # share by which the model MAE is below the booked MAE
    basis: dict[str, int]


def make_samples(cases: Iterable[Case], pol: Policy) -> list[Sample]:
    out = []
    for c in cases:
        a = actual_minutes(c, pol.basis)
        if a is not None:
            out.append(Sample(c, booked_minutes(c), a))
    return out


def accuracy(key: str, pairs: list[tuple[float, float]], within: float) -> Accuracy:
    """pairs are (predicted, actual) minutes."""
    if not pairs:
        return Accuracy(key, 0, None, None, None, None, None)
    errs = [a - p for p, a in pairs]
    return Accuracy(
        key, len(pairs), mean([p for p, _ in pairs]), mean([a for _, a in pairs]),
        sum(errs) / len(errs), sum(abs(e) for e in errs) / len(errs),
        sum(abs(e) <= within for e in errs) / len(errs))


def booked_pairs(samples: Iterable[Sample]) -> list[tuple[float, float]]:
    return [(s.booked, s.actual) for s in samples if s.booked is not None]


def accuracy_by(samples: list[Sample], keyfn: Callable[[Case], str], within: float,
                blank: str = "(none)") -> list[Accuracy]:
    groups: dict[str, list[Sample]] = defaultdict(list)
    names: dict[str, str] = {}
    for s in samples:
        raw = keyfn(s.case) or blank
        names.setdefault(raw.casefold(), raw)
        groups[raw.casefold()].append(s)
    rows = [accuracy(names[k], booked_pairs(v), within) for k, v in groups.items()]
    return sorted((r for r in rows if r.n), key=lambda r: (-r.n, r.key))


class Estimator:
    """Median of the surgeon x procedure history, falling back to service x procedure, then
    to the whole service. A level needs at least `min_history` earlier cases."""

    def __init__(self, min_history: int) -> None:
        self.min_history = min_history
        self.levels: tuple[dict[tuple[str, ...], list[float]], ...] = (
            defaultdict(list), defaultdict(list), defaultdict(list))

    @staticmethod
    def keys(c: Case) -> tuple[tuple[str, ...], ...]:
        s, p, v = c.surgeon.casefold(), c.procedure.casefold(), c.service.casefold()
        return (("s", s, p), ("v", v, p), ("v", v))

    def add(self, c: Case, actual: float) -> None:
        for level, key in zip(self.levels, self.keys(c), strict=True):
            insort(level[key], actual)

    def estimate(self, c: Case) -> tuple[float, str] | None:
        keys = self.keys(c)
        for i, (level, key) in enumerate(zip(self.levels, keys, strict=True)):
            if i == 0 and not (c.surgeon and c.procedure):
                continue
            if i == 1 and not (c.service and c.procedure):
                continue
            if i == 2 and not c.service:
                continue
            hist = level.get(key)
            if hist and len(hist) >= self.min_history:
                m = median(hist)
                assert m is not None
                return m, BASIS_LEVELS[i]
        return None




def backtest(samples: list[Sample], pol: Policy) -> BackTest:
    """Walk forward day by day: estimate each case from cases on earlier days only."""
    est = Estimator(pol.min_history)
    ordered = sorted(samples, key=lambda s: (
        s.case.day, s.case.sched_start or s.case.in_room or datetime.min, s.case.row))
    model_pairs: list[tuple[float, float]] = []
    booked_p: list[tuple[float, float]] = []
    basis = dict.fromkeys(BASIS_LEVELS, 0)
    no_history = 0
    i = 0
    while i < len(ordered):
        j = i
        while j < len(ordered) and ordered[j].case.day == ordered[i].case.day:
            j += 1
        for s in ordered[i:j]:
            got = est.estimate(s.case)
            if got is None:
                no_history += 1
            elif s.booked is not None:
                model_pairs.append((got[0], s.actual))
                booked_p.append((s.booked, s.actual))
                basis[got[1]] += 1
        for s in ordered[i:j]:
            est.add(s.case, s.actual)
        i = j
    bk = accuracy("booked", booked_p, pol.within_minutes)
    md = accuracy("better estimate", model_pairs, pol.within_minutes)
    gain = None if not bk.mae or md.mae is None else 1 - md.mae / bk.mae
    return BackTest(len(model_pairs), no_history, bk, md, gain, basis)


def estimate_table(samples: list[Sample], pol: Policy) -> list[Estimate]:
    """The estimate to use next: median actual per surgeon x procedure (needs min_history)."""
    groups: dict[tuple[str, str], list[Sample]] = defaultdict(list)
    names: dict[tuple[str, str], tuple[str, str, str]] = {}
    for s in samples:
        c = s.case
        if not c.surgeon or not c.procedure:
            continue
        k = (c.surgeon.casefold(), c.procedure.casefold())
        names.setdefault(k, (c.surgeon, c.procedure, c.service))
        groups[k].append(s)
    rows = []
    for k, items in groups.items():
        if len(items) < pol.min_history:
            continue
        med = median([s.actual for s in items])
        assert med is not None
        mb = mean([s.booked for s in items if s.booked is not None])
        sg, pr, sv = names[k]
        rows.append(Estimate(sg, pr, sv, len(items), med, mb, None if mb is None else med - mb))
    return sorted(rows, key=lambda r: (r.surgeon, r.procedure))
