"""Before/after impact for one issue type.

Each pair is the same issue type before and after a lesson reached escalation
management. The result keeps the raw sides and the delta. It does not read the
scorecard's quarter baseline and does not replace it. Figures are example data.
"""
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from measurement import CONFIG

ROOT = Path(__file__).parent
EXAMPLE = ROOT / "examples" / "lesson-impact.example.json"

EXAMPLE_LABEL = "example data"
COMPLEMENTS = "scorecard quarter baseline"
REACHED = "escalation management"

FILE_FIELDS = {"example", "label", "disclaimer", "as_of", "pairs"}
PAIR_FIELDS = {
    "id", "issue_type", "lesson_id", "title", "reached_on",
    "example", "label", "before", "after",
}
SIDE_FIELDS = {
    "window_start", "window_end", "escalations", "repeats",
    "median_resolve_hours", "volume", "issue_type",
}
SIDE_REQUIRED = (
    "window_start", "window_end", "escalations", "repeats",
    "median_resolve_hours", "volume",
)
QUARTER_FIELDS = {"baseline_quarters", "current_quarter", "groups"}

ISSUE_TYPES = {area["name"]: area["unit"] for area in CONFIG["areas"]}


class ImpactFailure(Exception):
    """Base class. ``failure_class`` is the class name."""

    def __init__(self, message):
        self.failure_class = type(self).__name__
        super().__init__(message)


class ImpactMissingField(ImpactFailure):
    pass


class ImpactUnlabeled(ImpactFailure):
    pass


class ImpactUnexpectedField(ImpactFailure):
    pass


class UnknownIssueType(ImpactFailure):
    pass


class MismatchedIssueType(ImpactFailure):
    pass


class WindowOutOfOrder(ImpactFailure):
    pass


class UnequalWindows(ImpactFailure):
    pass


class ImpactCountInvalid(ImpactFailure):
    pass


class RepeatsExceedEscalations(ImpactFailure):
    pass


class DuplicateImpactPair(ImpactFailure):
    pass


class QuarterBaselineRejected(ImpactFailure):
    pass


def _require(record, keys, where):
    missing = [key for key in keys if key not in record or record[key] in ("", None)]
    if missing:
        raise ImpactMissingField(f"{where} is missing {missing[0]}.")


def _example(record, where):
    if record.get("example") is not True or record.get("label") != EXAMPLE_LABEL:
        raise ImpactUnlabeled(f"{where} must be labeled example data.")


def _unexpected(record, allowed, where):
    extra = [key for key in record if key not in allowed]
    quarter = [key for key in extra if key in QUARTER_FIELDS]
    if quarter:
        raise QuarterBaselineRejected(
            f"{where} includes {quarter[0]}. This view does not replace the scorecard quarter baseline."
        )
    if extra:
        raise ImpactUnexpectedField(f"{where} includes unexpected field {sorted(extra)[0]}.")


def _day(value, where):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ImpactMissingField(f"{where} needs a YYYY-MM-DD date.") from exc


def _count(value, where, *, positive=False):
    if type(value) is not int or value < 0 or (positive and value == 0):
        kind = "a positive integer" if positive else "a whole number that is zero or more"
        raise ImpactCountInvalid(f"{where} must be {kind}.")
    return value


def _hours(value, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ImpactCountInvalid(f"{where} must be zero or more hours.")
    return value


def _span(start, end):
    return (end - start).days + 1


def _rate(escalations, volume):
    return escalations / volume * 100


@dataclass(frozen=True)
class Side:
    window_start: str
    window_end: str
    window_days: int
    escalations: int
    repeats: int
    median_resolve_hours: int | float
    volume: int
    escalation_rate_per_100: float

    def as_dict(self):
        return {
            "window_start": self.window_start,
            "window_end": self.window_end,
            "window_days": self.window_days,
            "escalations": self.escalations,
            "repeats": self.repeats,
            "median_resolve_hours": self.median_resolve_hours,
            "volume": self.volume,
            "escalation_rate_per_100": self.escalation_rate_per_100,
        }


@dataclass(frozen=True)
class Delta:
    escalations: int
    repeats: int
    median_resolve_hours: int | float
    escalation_rate_per_100: float

    def as_dict(self):
        return {
            "escalations": self.escalations,
            "repeats": self.repeats,
            "median_resolve_hours": self.median_resolve_hours,
            "escalation_rate_per_100": self.escalation_rate_per_100,
        }


@dataclass(frozen=True)
class ImpactPair:
    id: str
    issue_type: str
    unit: str
    lesson_id: str
    title: str
    reached_on: str
    before: Side
    after: Side
    delta: Delta

    def as_dict(self):
        return {
            "id": self.id,
            "issue_type": self.issue_type,
            "unit": self.unit,
            "lesson_id": self.lesson_id,
            "title": self.title,
            "reached_on": self.reached_on,
            "reached": REACHED,
            "example": True,
            "label": EXAMPLE_LABEL,
            "before": self.before.as_dict(),
            "after": self.after.as_dict(),
            "delta": self.delta.as_dict(),
        }


def _side(pair_id, issue_type, which, raw):
    where = f"Pair {pair_id} {which} side"
    if not isinstance(raw, dict):
        raise ImpactMissingField(f"{where} needs to be an object.")
    _unexpected(raw, SIDE_FIELDS, where)
    _require(raw, SIDE_REQUIRED, where)
    if "issue_type" in raw and raw["issue_type"] != issue_type:
        raise MismatchedIssueType(
            f"{where} names {raw['issue_type']}. The pair issue type is {issue_type}."
        )
    start = _day(raw["window_start"], f"{where} window_start")
    end = _day(raw["window_end"], f"{where} window_end")
    if start > end:
        raise WindowOutOfOrder(f"{where} starts on {raw['window_start']}, after it ends.")
    escalations = _count(raw["escalations"], f"{where} escalations")
    repeats = _count(raw["repeats"], f"{where} repeats")
    if repeats > escalations:
        raise RepeatsExceedEscalations(
            f"{where} repeats ({repeats}) exceed escalations ({escalations})."
        )
    hours = _hours(raw["median_resolve_hours"], f"{where} median_resolve_hours")
    volume = _count(raw["volume"], f"{where} volume", positive=True)
    return Side(
        window_start=start.isoformat(),
        window_end=end.isoformat(),
        window_days=_span(start, end),
        escalations=escalations,
        repeats=repeats,
        median_resolve_hours=hours,
        volume=volume,
        escalation_rate_per_100=_rate(escalations, volume),
    ), start, end


def _check_windows(pair_id, reached, as_of, before, before_end, after, after_end):
    if before_end >= reached:
        raise WindowOutOfOrder(
            f"Pair {pair_id} before window ends on {before.window_end}, "
            f"on or after the lesson reached escalation management on {reached.isoformat()}."
        )
    if after.window_start != reached.isoformat():
        raise WindowOutOfOrder(
            f"Pair {pair_id} after window starts on {after.window_start}. "
            f"It has to start on {reached.isoformat()}, the day the lesson reached escalation management."
        )
    if after_end > as_of:
        raise WindowOutOfOrder(
            f"Pair {pair_id} after window ends on {after.window_end}, after as_of {as_of.isoformat()}."
        )
    if before.window_days != after.window_days:
        raise UnequalWindows(
            f"Pair {pair_id} before window is {before.window_days} days and the after window "
            f"is {after.window_days} days. Compare equal windows."
        )


def _pair(raw, as_of):
    if not isinstance(raw, dict):
        raise ImpactMissingField("A pair needs to be an object.")
    pair_id = raw.get("id", "?")
    where = f"Pair {pair_id}"
    _unexpected(raw, PAIR_FIELDS, where)
    _require(raw, ("id", "issue_type", "lesson_id", "title", "reached_on", "example", "label", "before", "after"), where)
    _example(raw, where)
    issue_type = raw["issue_type"]
    if issue_type not in ISSUE_TYPES:
        known = ", ".join(ISSUE_TYPES)
        raise UnknownIssueType(
            f"{where} names unknown issue type {issue_type}. Issue types are the scorecard product areas: {known}."
        )
    reached = _day(raw["reached_on"], f"{where} reached_on")
    if reached > as_of:
        raise WindowOutOfOrder(
            f"{where} reached escalation management on {reached.isoformat()}, after as_of {as_of.isoformat()}."
        )
    before, _before_start, before_end = _side(raw["id"], issue_type, "before", raw["before"])
    after, _after_start, after_end = _side(raw["id"], issue_type, "after", raw["after"])
    _check_windows(raw["id"], reached, as_of, before, before_end, after, after_end)
    delta = Delta(
        escalations=after.escalations - before.escalations,
        repeats=after.repeats - before.repeats,
        median_resolve_hours=after.median_resolve_hours - before.median_resolve_hours,
        escalation_rate_per_100=after.escalation_rate_per_100 - before.escalation_rate_per_100,
    )
    return ImpactPair(
        id=raw["id"],
        issue_type=issue_type,
        unit=ISSUE_TYPES[issue_type],
        lesson_id=raw["lesson_id"],
        title=raw["title"],
        reached_on=reached.isoformat(),
        before=before,
        after=after,
        delta=delta,
    )


def load_impact(path=None):
    """Validate the example impact file and return raw pairs with deltas.

    The quarter baseline is not read. ``replaces_quarter_baseline`` stays false.
    """
    payload = json.loads(Path(path or EXAMPLE).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ImpactMissingField("Impact file needs an object.")
    where = "Impact file"
    _unexpected(payload, FILE_FIELDS, where)
    _require(payload, ("example", "label", "disclaimer", "as_of", "pairs"), where)
    _example(payload, where)
    if "example" not in str(payload["disclaimer"]).lower():
        raise ImpactUnlabeled(f"{where} disclaimer has to say this is example data.")
    as_of = _day(payload["as_of"], f"{where} as_of")
    pairs = payload["pairs"]
    if not isinstance(pairs, list) or not pairs:
        raise ImpactMissingField(f"{where} needs at least one pair.")
    built = []
    seen = set()
    for item in pairs:
        pair = _pair(item, as_of)
        if pair.id in seen:
            raise DuplicateImpactPair(f"{where} has two pairs with id {pair.id}.")
        seen.add(pair.id)
        built.append(pair)
    return {
        "example": True,
        "label": EXAMPLE_LABEL,
        "disclaimer": payload["disclaimer"],
        "as_of": as_of.isoformat(),
        "complements": COMPLEMENTS,
        "replaces_quarter_baseline": False,
        "pairs": tuple(built),
    }
