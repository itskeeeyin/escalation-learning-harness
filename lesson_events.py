"""Lesson-attention events for lessons-learned artifacts.

This sits beside the influence scorecard. It reads ``LIFECYCLE`` and ``OWNERS``
and does not change them. It does not score an attention index, call a tracker,
or connect to a company system. Names in the example file are invented.
"""
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from lesson_metrics import HANDOFF_TEAMS
from measurement import CONFIG, LIFECYCLE, OWNERS

ROOT = Path(__file__).parent
EXAMPLE = ROOT / "examples" / "lesson-attention.example.json"

HOLD_DAYS = CONFIG["hold_days"]
STALL_DAYS = 14
EXAMPLE_LABEL = "example data"

ARTIFACT_STATES = ("Opened", "In progress", "Done", "Held")
# Each lifecycle stage belongs to one artifact state. Stalled and won't-do are flags.
STATE_LIFECYCLE = {
    "Opened": ("created",),
    "In progress": ("routed", "accepted", "implemented"),
    "Done": ("verified",),
    "Held": ("held",),
}
MILESTONE_TYPES = (
    "status_change",
    "owner_assigned",
    "handoff",
    "evidence_attached",
    "done_declared",
    "recurrence_detected",
    "problem_opened",
    "known_error_recorded",
    "change_implemented",
)
ACTIVITY_TYPES = (
    "comment",
    "field_update",
    "link_added",
    "attachment_added",
    "worklog",
    "mention",
    "watcher_added",
)
DERIVED_TYPE = "collaborator_join"
INPUT_TYPES = MILESTONE_TYPES + ACTIVITY_TYPES
OWNER_TEAMS = tuple(name for name, _blurb in OWNERS)

_REQUIRED = ("id", "type", "at", "team", "actor", "example", "label")
_EXTRA = {
    "status_change": ("state", "lifecycle"),
    "owner_assigned": ("owner",),
    "handoff": ("function",),
    "evidence_attached": ("evidence_ref",),
    "comment": ("text",),
    "field_update": ("field",),
    "link_added": ("link",),
    "attachment_added": ("attachment",),
    "worklog": ("minutes",),
    "mention": ("mentioned",),
    "watcher_added": ("watcher",),
}


class LessonEventFailure(Exception):
    """Base class. ``failure_class`` is the class name."""

    def __init__(self, message):
        self.failure_class = type(self).__name__
        super().__init__(message)


class UnknownEventType(LessonEventFailure):
    pass


class EventMissingField(LessonEventFailure):
    pass


class EventOutOfOrder(LessonEventFailure):
    pass


class UnknownTeam(LessonEventFailure):
    pass


class ExampleLabelMissing(LessonEventFailure):
    pass


class UnknownHandoffFunction(LessonEventFailure):
    pass


class HandoffTeamMismatch(LessonEventFailure):
    pass


def _require(record, keys, where):
    missing = [key for key in keys if key not in record or record[key] in ("", None)]
    if missing:
        raise EventMissingField(f"{where} is missing {missing[0]}.")


def _example(record, where):
    if record.get("example") is not True or record.get("label") != EXAMPLE_LABEL:
        raise ExampleLabelMissing(f"{where} must be labeled example data.")


def _day(value, where):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise EventMissingField(f"{where} needs a YYYY-MM-DD date.") from exc


def _track(event_type):
    if event_type in MILESTONE_TYPES:
        return "milestone"
    if event_type in ACTIVITY_TYPES or event_type == DERIVED_TYPE:
        return "engagement"
    raise UnknownEventType(f"Unknown event type {event_type}.")


@dataclass(frozen=True)
class Event:
    id: str
    artifact_id: str
    type: str
    track: str
    at: str
    team: str
    actor: str
    example: bool
    label: str
    derived: bool = False
    is_new_collaborator: bool | None = None
    is_new_team: bool | None = None
    source_event: str | None = None
    detail: dict = field(default_factory=dict)

    def as_dict(self):
        body = {
            "id": self.id,
            "artifact_id": self.artifact_id,
            "type": self.type,
            "track": self.track,
            "at": self.at,
            "team": self.team,
            "actor": self.actor,
            "example": self.example,
            "label": self.label,
            "derived": self.derived,
        }
        if self.derived:
            body["is_new_collaborator"] = self.is_new_collaborator
            body["is_new_team"] = self.is_new_team
            body["source_event"] = self.source_event
        body.update(self.detail)
        return body


@dataclass(frozen=True)
class Artifact:
    id: str
    title: str
    state: str
    lifecycle: str
    stalled: bool
    wont_do: bool
    done: bool
    example: bool
    label: str
    events: tuple

    def as_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "state": self.state,
            "lifecycle": self.lifecycle,
            "stalled": self.stalled,
            "wont_do": self.wont_do,
            "done": self.done,
            "example": self.example,
            "label": self.label,
            "events": [event.as_dict() for event in self.events],
        }


def _check_transition(artifact_id, current, nxt, day, verified_on, recurred_on, evidence, declared):
    if current is None:
        if nxt != "created":
            raise EventOutOfOrder(f"{artifact_id} must open at created before {nxt}.")
        return
    current_at = LIFECYCLE.index(current)
    next_at = LIFECYCLE.index(nxt)
    if next_at == current_at + 1:
        if nxt == "verified" and not evidence:
            raise EventOutOfOrder(f"{artifact_id} reached verified with no evidence attached.")
        if nxt == "held":
            if not declared or verified_on is None:
                raise EventOutOfOrder(f"{artifact_id} reached held before done was declared.")
            if (day - verified_on).days < HOLD_DAYS:
                raise EventOutOfOrder(
                    f"{artifact_id} reached held before the {HOLD_DAYS}-day hold finished."
                )
            if recurred_on is not None and verified_on <= recurred_on <= day:
                raise EventOutOfOrder(f"{artifact_id} cannot be held after a recurrence in the hold.")
        return
    if recurred_on is not None and nxt == "routed" and current in ("verified", "held"):
        return
    raise EventOutOfOrder(f"{artifact_id} moved from {current} to {nxt} out of order.")


def _people_from(raw):
    found = [("actor", raw["actor"], raw["team"])]
    if raw["type"] == "mention":
        found.append(("mentioned", raw["mentioned"], raw.get("mentioned_team", raw["team"])))
    if raw["type"] == "watcher_added":
        found.append(("watcher", raw["watcher"], raw.get("watcher_team", raw["team"])))
    return found


def _derive_joins(artifact_id, raw_events, owner):
    seen_people = set()
    seen_teams = set()
    derived = []
    if owner:
        seen_people.add(owner)
    for raw in raw_events:
        if raw["team"] not in seen_teams and raw["type"] == "owner_assigned":
            seen_teams.add(raw["team"])
        for role, person, team in _people_from(raw):
            if team not in OWNER_TEAMS:
                raise UnknownTeam(f"{raw['id']} names unknown team {team}.")
            if raw["type"] not in ACTIVITY_TYPES:
                seen_people.add(person)
                seen_teams.add(team)
                continue
            if person in seen_people or person == owner:
                continue
            new_team = team not in seen_teams
            seen_people.add(person)
            seen_teams.add(team)
            derived.append(Event(
                id=f"{raw['id']}-join-{role}",
                artifact_id=artifact_id,
                type=DERIVED_TYPE,
                track="engagement",
                at=raw["at"],
                team=team,
                actor=person,
                example=True,
                label=EXAMPLE_LABEL,
                derived=True,
                is_new_collaborator=True,
                is_new_team=new_team,
                source_event=raw["id"],
                detail={"role": role},
            ))
    return derived


def _event(artifact_id, raw):
    where = f"Event {raw.get('id', '?')} on {artifact_id}"
    _require(raw, _REQUIRED, where)
    _example(raw, where)
    if raw["type"] == DERIVED_TYPE:
        raise UnknownEventType(f"{where} uses {DERIVED_TYPE}, which is derived and cannot be supplied.")
    if raw["type"] not in INPUT_TYPES:
        raise UnknownEventType(f"{where} has unknown event type {raw['type']}.")
    if raw["team"] not in OWNER_TEAMS:
        raise UnknownTeam(f"{where} names unknown team {raw['team']}.")
    _day(raw["at"], where)
    _require(raw, _EXTRA.get(raw["type"], ()), where)
    detail_keys = set(raw) - set(_REQUIRED) - {"artifact_id"}
    detail = {key: raw[key] for key in detail_keys}
    if raw["type"] == "handoff":
        expected = HANDOFF_TEAMS.get(raw["function"])
        if expected is None:
            raise UnknownHandoffFunction(f"{where} has unknown handoff function {raw['function']}.")
        if raw["team"] != expected:
            raise HandoffTeamMismatch(
                f"{where} sends {raw['function']} to {raw['team']}. The mapped team is {expected}."
            )
    if raw["type"] == "status_change":
        state = raw["state"]
        lifecycle = raw["lifecycle"]
        if state not in ARTIFACT_STATES:
            raise EventOutOfOrder(f"{where} has unknown state {state}.")
        if lifecycle not in LIFECYCLE:
            raise EventOutOfOrder(f"{where} has lifecycle {lifecycle}, which is not in LIFECYCLE.")
        if lifecycle not in STATE_LIFECYCLE[state]:
            raise EventOutOfOrder(f"{where} maps state {state} to {lifecycle}, which does not match.")
    return Event(
        id=raw["id"],
        artifact_id=artifact_id,
        type=raw["type"],
        track=_track(raw["type"]),
        at=raw["at"],
        team=raw["team"],
        actor=raw["actor"],
        example=True,
        label=EXAMPLE_LABEL,
        detail=detail,
    )


def _artifact(raw, as_of):
    where = f"Artifact {raw.get('id', '?')}"
    _require(raw, ("id", "title", "example", "label", "wont_do", "events"), where)
    _example(raw, where)
    if not isinstance(raw["events"], list) or not raw["events"]:
        raise EventMissingField(f"{where} needs at least one event.")
    events = [_event(raw["id"], item) for item in raw["events"]]
    ordered = tuple(sorted(events, key=lambda item: (item.at, item.id)))
    if [item.id for item in ordered] != [item.id for item in events]:
        raise EventOutOfOrder(f"{where} lists events out of date order.")
    lifecycle = None
    verified_on = None
    recurred_on = None
    evidence = False
    declared = False
    owner = None
    last_milestone = None
    for previous, item in zip(ordered, ordered[1:]):
        if item.at < previous.at:
            raise EventOutOfOrder(f"{item.id} is dated before {previous.id}.")
    for item in ordered:
        day = date.fromisoformat(item.at)
        if item.type in MILESTONE_TYPES:
            last_milestone = day
        if item.type == "evidence_attached":
            evidence = True
        elif item.type == "done_declared":
            if not evidence or lifecycle != "verified":
                raise EventOutOfOrder(f"{item.id} declares done before verified evidence.")
            declared = True
        elif item.type == "recurrence_detected":
            if lifecycle not in ("verified", "held"):
                raise EventOutOfOrder(f"{item.id} reports a recurrence before verification.")
            recurred_on = day
        elif item.type == "status_change":
            _check_transition(
                raw["id"], lifecycle, item.detail["lifecycle"], day,
                verified_on, recurred_on, evidence, declared,
            )
            lifecycle = item.detail["lifecycle"]
            if lifecycle == "verified":
                verified_on = day
                recurred_on = None
        elif item.type == "owner_assigned":
            owner = item.detail["owner"]
    if lifecycle is None:
        raise EventOutOfOrder(f"{where} never set a lifecycle status.")
    state = next(name for name, stages in STATE_LIFECYCLE.items() if lifecycle in stages)
    if raw["wont_do"] and state in ("Done", "Held"):
        raise EventOutOfOrder(f"{where} is marked won't do and also {state}.")
    stalled = (
        state not in ("Done", "Held")
        and not raw["wont_do"]
        and last_milestone is not None
        and (as_of - last_milestone).days >= STALL_DAYS
    )
    done = state == "Held" and declared and evidence and recurred_on is None
    joins = _derive_joins(raw["id"], raw["events"], owner)
    merged = []
    for item in ordered:
        merged.append(item)
        merged.extend(join for join in joins if join.source_event == item.id)
    return Artifact(
        id=raw["id"],
        title=raw["title"],
        state=state,
        lifecycle=lifecycle,
        stalled=stalled,
        wont_do=bool(raw["wont_do"]),
        done=done,
        example=True,
        label=EXAMPLE_LABEL,
        events=tuple(merged),
    )


def load_attention(path=None):
    """Validate the example attention file and return artifact records."""
    payload = json.loads(Path(path or EXAMPLE).read_text(encoding="utf-8"))
    _example(payload, "Attention file")
    _require(payload, ("as_of", "artifacts"), "Attention file")
    as_of = _day(payload["as_of"], "Attention file as_of")
    if not isinstance(payload["artifacts"], list) or not payload["artifacts"]:
        raise EventMissingField("Attention file needs at least one artifact.")
    artifacts = tuple(_artifact(item, as_of) for item in payload["artifacts"])
    return {
        "example": True,
        "label": EXAMPLE_LABEL,
        "as_of": payload["as_of"],
        "hold_days": HOLD_DAYS,
        "stall_days": STALL_DAYS,
        "artifacts": artifacts,
    }
