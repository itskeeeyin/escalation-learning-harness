# Lesson attention

This page describes the event schema and the example attention index for lessons-learned artifacts. It sits beside the [influence scorecard](measuring-influence.md). It does not replace that scorecard. The index is an example calculation on invented events. It is not a live score.

## Two tracks

Milestone events change the artifact's status or hand it to another function. Engagement events are activity on the artifact. A collaborator-join is derived from engagement. It is not stored in the example file.

| Track | Event types |
| --- | --- |
| Milestone | `status_change`, `owner_assigned`, `handoff`, `evidence_attached`, `done_declared`, `recurrence_detected`, `problem_opened`, `known_error_recorded`, `change_implemented` |
| Engagement | `comment`, `field_update`, `link_added`, `attachment_added`, `worklog`, `mention`, `watcher_added` |
| Engagement, derived | `collaborator_join`, with `is_new_collaborator` and `is_new_team` |

A handoff keeps its `function` string and a `team`. The function stays on the event so two functions that share a team can still be told apart. The map from function to team is data in `lesson_metrics.HANDOFF_TEAMS`.

| Function | Team |
| --- | --- |
| PS | Field / professional services engineers |
| FDEs | Field / professional services engineers |
| Training | Support |
| DC ops | Data center / hardware operations |
| SAs | Solutions Architects |

## States

Artifact states map onto the existing lifecycle. That lifecycle is unchanged: created, routed, accepted, implemented, verified, held. The hold is still 30 days.

| Artifact state | Lifecycle stages |
| --- | --- |
| Opened | created |
| In progress | routed, accepted, implemented |
| Done | verified |
| Held | held |

Stalled and won't-do are flags, not states. An artifact is stalled when it is not Done, not Held, and not won't-do, and 14 days have passed since its last milestone. Done, as a finished outcome, means verified evidence, an explicit done declaration, and no recurrence during the 30-day hold. That finished outcome is the Held state.

Done and Held artifacts are not scored.

## Example index

`lesson_metrics` scores the other artifacts. Defaults are configurable: stall line 14 days, activity target 8, team target 5, new-collaborator target 2, weights 0.4 / 0.3 / 0.3.

Freshness is 100 on the day of the last milestone and falls in a straight line to 0 at the stall line. Activity score is the activity-event count divided by the activity target, capped at 100. Engagement score is the average of two capped shares: distinct teams divided by the team target, and new collaborators divided by the collaborator target. The index is `0.4 × freshness + 0.3 × activity score + 0.3 × engagement score`, clamped to 0–100.

A bad weight, target, or date raises `AttentionConfigInvalid` or `AttentionInputInvalid`. A handoff whose function is not in the map raises `UnknownHandoffFunction`. A handoff whose team does not match the map raises `HandoffTeamMismatch`.

## Example file

`examples/lesson-attention.example.json` is labeled example data. The people in it are invented. `lesson_events.load_attention` checks event types, required fields, team names, example labels, and order. Invalid input raises `UnknownEventType`, `EventMissingField`, `EventOutOfOrder`, `UnknownTeam`, or `ExampleLabelMissing`.
