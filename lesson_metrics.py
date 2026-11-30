"""Attention, stall, done, and pattern-detection rules for lesson artifacts.

The attention index is an example calculation on labeled example events. It
does not read a tracker, and it is not a live score. Done and Held artifacts
are not scored. The handoff map is data: the function string stays on the
event. Time to detect a pattern is the wait from the first customer report
to the incident declaration, computed from a labeled example file.
"""
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).parent
INCIDENT_EXAMPLE = ROOT / "examples" / "escalation-to-incident.example.json"
EXAMPLE_STAMP = "EXAMPLE DATA"

HANDOFF_TEAMS = {
    "PS": "Field / professional services engineers",
    "FDEs": "Field / professional services engineers",
    "Training": "Support",
    "DC ops": "Data center / hardware operations",
    "SAs": "Solutions Architects",
}

UNSCORED_STATES = frozenset({"Done", "Held"})


class LessonMetricFailure(Exception):
    """Base class. ``failure_class`` is the class name."""

    def __init__(self, message):
        self.failure_class = type(self).__name__
        super().__init__(message)


class AttentionConfigInvalid(LessonMetricFailure):
    pass


class AttentionInputInvalid(LessonMetricFailure):
    pass


class PatternDetectInputInvalid(LessonMetricFailure):
    pass


class FirstReportTimestampMissing(LessonMetricFailure):
    pass


class IncidentDeclaredTimestampMissing(LessonMetricFailure):
    pass


class IncidentDeclaredBeforeFirstReport(LessonMetricFailure):
    pass


@dataclass(frozen=True)
class AttentionConfig:
    stall_days: int = 14
    activity_target: int = 8
    team_target: int = 5
    collaborator_target: int = 2
    freshness_weight: float = 0.4
    activity_weight: float = 0.3
    engagement_weight: float = 0.3

    def __post_init__(self):
        for name in ("stall_days", "activity_target", "team_target", "collaborator_target"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise AttentionConfigInvalid(f"{name} must be a positive integer.")
        weights = (self.freshness_weight, self.activity_weight, self.engagement_weight)
        for name, value in zip(("freshness_weight", "activity_weight", "engagement_weight"), weights):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise AttentionConfigInvalid(f"{name} must be a number.")
            if value < 0:
                raise AttentionConfigInvalid(f"{name} cannot be negative.")
        if abs(sum(weights) - 1) > 1e-9:
            raise AttentionConfigInvalid("Attention weights must sum to 1.")


def freshness(days_since_milestone, stall_days):
    """100 on the milestone day, 0 at the stall line, linear in between."""
    if stall_days <= 0:
        raise AttentionConfigInvalid("stall_days must be a positive integer.")
    if days_since_milestone <= 0:
        return 100.0
    if days_since_milestone >= stall_days:
        return 0.0
    return 100.0 * (1 - days_since_milestone / stall_days)


def _share(count, target):
    return min(100.0, 100.0 * count / target)


def is_stalled(state, wont_do, days_since_milestone, stall_days):
    """Open work with no milestone for stall_days. Done, Held, and won't-do are not stalled."""
    if state in UNSCORED_STATES or wont_do:
        return False
    return days_since_milestone >= stall_days


def is_done(state, evidence, declared, recurrence_in_hold):
    """Held, with verified evidence, a done declaration, and a clear hold."""
    return state == "Held" and evidence and declared and not recurrence_in_hold


def _clamp(value):
    return min(100.0, max(0.0, value))


@dataclass(frozen=True)
class AttentionScore:
    artifact_id: str
    scored: bool
    attention: float | None
    freshness: float | None
    activity_score: float | None
    engagement_score: float | None
    stalled: bool
    done: bool
    state: str
    days_since_milestone: int
    activity_count: int
    team_count: int
    new_collaborators: int

    def as_dict(self):
        return {
            "artifact_id": self.artifact_id,
            "scored": self.scored,
            "attention": self.attention,
            "freshness": self.freshness,
            "activity_score": self.activity_score,
            "engagement_score": self.engagement_score,
            "stalled": self.stalled,
            "done": self.done,
            "state": self.state,
            "days_since_milestone": self.days_since_milestone,
            "activity_count": self.activity_count,
            "team_count": self.team_count,
            "new_collaborators": self.new_collaborators,
            "example": True,
        }


def score_artifact(artifact, as_of, config=None):
    """Score one loaded artifact. Done and Held return no index."""
    config = config or AttentionConfig()
    if isinstance(as_of, str):
        try:
            as_of = date.fromisoformat(as_of)
        except ValueError as exc:
            raise AttentionInputInvalid("as_of needs a YYYY-MM-DD date.") from exc
    events = getattr(artifact, "events", None)
    if not events:
        raise AttentionInputInvalid(f"{getattr(artifact, 'id', '?')} has no events to score.")
    from lesson_events import ACTIVITY_TYPES, DERIVED_TYPE
    milestones = [event for event in events if event.track == "milestone"]
    if not milestones:
        raise AttentionInputInvalid(f"{artifact.id} has no milestone to measure freshness from.")
    last = max(date.fromisoformat(event.at) for event in milestones)
    days = (as_of - last).days
    if days < 0:
        raise AttentionInputInvalid(f"{artifact.id} has a milestone after as_of.")
    activity_count = sum(1 for event in events if event.type in ACTIVITY_TYPES)
    teams = {event.team for event in events if event.type in ACTIVITY_TYPES or event.track == "milestone"}
    collaborators = sum(1 for event in events if event.type == DERIVED_TYPE and event.is_new_collaborator)
    evidence = any(event.type == "evidence_attached" for event in events)
    declared = any(event.type == "done_declared" for event in events)
    recurrence_in_hold = any(event.type == "recurrence_detected" for event in events) and artifact.state != "Held"
    done = is_done(artifact.state, evidence, declared, recurrence_in_hold)
    stalled = is_stalled(artifact.state, artifact.wont_do, days, config.stall_days)
    if artifact.state in UNSCORED_STATES:
        return AttentionScore(
            artifact_id=artifact.id, scored=False, attention=None, freshness=None,
            activity_score=None, engagement_score=None, stalled=False, done=done,
            state=artifact.state, days_since_milestone=days, activity_count=activity_count,
            team_count=len(teams), new_collaborators=collaborators,
        )
    fresh = freshness(days, config.stall_days)
    activity_score = _share(activity_count, config.activity_target)
    team_score = _share(len(teams), config.team_target)
    collaborator_score = _share(collaborators, config.collaborator_target)
    engagement_score = (team_score + collaborator_score) / 2
    attention = _clamp(
        config.freshness_weight * fresh
        + config.activity_weight * activity_score
        + config.engagement_weight * engagement_score
    )
    return AttentionScore(
        artifact_id=artifact.id, scored=True, attention=attention, freshness=fresh,
        activity_score=activity_score, engagement_score=engagement_score, stalled=stalled,
        done=False, state=artifact.state, days_since_milestone=days, activity_count=activity_count,
        team_count=len(teams), new_collaborators=collaborators,
    )


def score_attention(loaded, config=None):
    """Score every artifact in a load_attention result."""
    if not loaded or "artifacts" not in loaded or "as_of" not in loaded:
        raise AttentionInputInvalid("Attention scoring needs loaded artifacts and as_of.")
    scores = tuple(score_artifact(artifact, loaded["as_of"], config) for artifact in loaded["artifacts"])
    return {"example": True, "as_of": loaded["as_of"], "scores": scores}


def score_example(config=None):
    from lesson_events import load_attention
    return score_attention(load_attention(), config)


@dataclass(frozen=True)
class TimeToDetectPattern:
    incident_id: str
    first_report_ticket: str | None
    first_report_at: str
    incident_declared_at: str
    minutes: int
    label: str

    def as_dict(self):
        return {
            "incident_id": self.incident_id,
            "first_report_ticket": self.first_report_ticket,
            "first_report_at": self.first_report_at,
            "incident_declared_at": self.incident_declared_at,
            "minutes": self.minutes,
            "label": self.label,
            "example": True,
        }


def _load_pattern_source(source):
    if source is None:
        source = INCIDENT_EXAMPLE
    if isinstance(source, dict):
        return source
    path = Path(source)
    if not path.is_file():
        raise PatternDetectInputInvalid(
            f"Example escalation-to-incident file not found: {path}"
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PatternDetectInputInvalid(
            f"Example file is not valid JSON: {path}"
        ) from exc
    if not isinstance(payload, dict):
        raise PatternDetectInputInvalid(f"Example file must be an object: {path}")
    return payload


def _require_example_stamp(payload):
    if payload.get("stamp") != EXAMPLE_STAMP or payload.get("example") is not True:
        raise PatternDetectInputInvalid("Example file must be labeled EXAMPLE DATA.")
    disclaimer = payload.get("disclaimer")
    if not isinstance(disclaimer, str) or EXAMPLE_STAMP not in disclaimer:
        raise PatternDetectInputInvalid("Example disclaimer must include EXAMPLE DATA.")
    customers = payload.get("customers")
    if isinstance(customers, list):
        for customer in customers:
            if not isinstance(customer, dict) or not customer.get("invented"):
                raise PatternDetectInputInvalid(
                    f"Customer {customer.get('name', customer.get('id')) if isinstance(customer, dict) else customer} must be marked invented."
                )


def _parse_when(value, missing_class, message):
    if not value or not isinstance(value, str):
        raise missing_class(message)
    try:
        moment = datetime.fromisoformat(value)
    except ValueError as exc:
        raise PatternDetectInputInvalid(message) from exc
    if moment.tzinfo is None:
        raise PatternDetectInputInvalid(f"{message} Timezone is required.")
    return moment


def _format_wait(minutes):
    hours, remainder = divmod(minutes, 60)
    return f"{hours}h {remainder}m"


def _incident_record(payload, incident_id):
    incident = payload.get("incident")
    if not isinstance(incident, dict):
        raise PatternDetectInputInvalid("Example file is missing the incident.")
    found_id = incident.get("id")
    if not found_id:
        raise PatternDetectInputInvalid("Example file is missing the incident id.")
    if incident_id is None:
        incident_id = found_id
    elif found_id != incident_id:
        raise PatternDetectInputInvalid(
            f"Example file incident is {found_id}, not {incident_id}."
        )
    return incident, incident_id


def _first_report(payload, incident):
    incident_id = incident["id"]
    children = incident.get("child_tickets") or []
    if not isinstance(children, list):
        raise PatternDetectInputInvalid(
            f"{incident_id} child_tickets must be a list."
        )
    child_ids = {item for item in children if isinstance(item, str)}
    tickets = payload.get("tickets")
    if not isinstance(tickets, list) or not tickets:
        raise FirstReportTimestampMissing(
            f"{incident_id} has no first-report timestamp: the example file has no tickets."
        )
    linked = []
    for ticket in tickets:
        if not isinstance(ticket, dict):
            raise PatternDetectInputInvalid("Every ticket must be an object.")
        if ticket.get("linked_incident") == incident_id or ticket.get("id") in child_ids:
            linked.append(ticket)
    if not linked:
        raise FirstReportTimestampMissing(
            f"{incident_id} has no first-report timestamp: no linked customer ticket was found."
        )
    parsed = []
    for ticket in linked:
        ticket_id = ticket.get("id") or "?"
        moment = _parse_when(
            ticket.get("opened_at"),
            FirstReportTimestampMissing,
            f"{ticket_id} is missing a first-report timestamp.",
        )
        parsed.append((moment, ticket.get("opened_at"), ticket_id))
    parsed.sort(key=lambda item: item[0])
    moment, raw, ticket_id = parsed[0]
    return moment, raw, ticket_id


def time_to_detect_pattern(source=None, incident_id=None):
    """Minutes from the first customer report to the incident declaration.

    ``source`` is a path or a loaded example object. With no source, the
    checked-in escalation-to-incident example is used. The first report is
    the earliest linked customer ticket, not an unlinked missed signal. The
    result is example data, not a live score.
    """
    payload = _load_pattern_source(source)
    _require_example_stamp(payload)
    incident, incident_id = _incident_record(payload, incident_id)
    declared = _parse_when(
        incident.get("declared_at"),
        IncidentDeclaredTimestampMissing,
        f"{incident_id} is missing an incident-declared timestamp.",
    )
    first_at, first_raw, ticket_id = _first_report(payload, incident)
    if declared < first_at:
        raise IncidentDeclaredBeforeFirstReport(
            f"{incident_id} was declared before the first customer report."
        )
    minutes = int((declared - first_at).total_seconds() // 60)
    return TimeToDetectPattern(
        incident_id=incident_id,
        first_report_ticket=ticket_id,
        first_report_at=first_raw,
        incident_declared_at=incident["declared_at"],
        minutes=minutes,
        label=_format_wait(minutes),
    )
