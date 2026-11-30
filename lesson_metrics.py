"""Attention, stall, and done rules for lesson artifacts.

The index is an example calculation on labeled example events. It does not
read a tracker, and it is not a live score. Done and Held artifacts are not
scored. The handoff map is data: the function string stays on the event.
"""
from dataclasses import dataclass
from datetime import date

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
