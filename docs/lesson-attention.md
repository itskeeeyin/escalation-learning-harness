# Lesson attention

This page describes the event schema for lessons-learned artifacts. It sits beside the [influence scorecard](measuring-influence.md). It does not replace that scorecard, and it does not compute the attention index. A later pass can combine the two tracks into a 0–100 index. Nothing here is a live feed.

## Two tracks

Milestone events change the artifact's status or hand it to another function. Engagement events are activity on the artifact. A collaborator-join is derived from engagement. It is not stored in the example file.

| Track | Event types |
| --- | --- |
| Milestone | `status_change`, `owner_assigned`, `handoff`, `evidence_attached`, `done_declared`, `recurrence_detected`, `problem_opened`, `known_error_recorded`, `change_implemented` |
| Engagement | `comment`, `field_update`, `link_added`, `attachment_added`, `worklog`, `mention`, `watcher_added` |
| Engagement, derived | `collaborator_join`, with `is_new_collaborator` and `is_new_team` |

A handoff records a `function` string and a `team`. The team is one of the eight scorecard owners. This schema does not map the five handoff functions onto those owners.

## States

Artifact states map onto the existing lifecycle. That lifecycle is unchanged: created, routed, accepted, implemented, verified, held. The hold is still 30 days.

| Artifact state | Lifecycle stages |
| --- | --- |
| Opened | created |
| In progress | routed, accepted, implemented |
| Done | verified |
| Held | held |

Stalled and won't-do are flags, not states. An artifact is stalled when it is still Opened or In progress and 14 days have passed since its last milestone. Done, as a finished outcome, means verified evidence, a done declaration, and no recurrence during the hold. That finished outcome is the Held state (`done` on the loaded record).

## Example file

`examples/lesson-attention.example.json` is labeled example data. The people in it are invented. `lesson_events.load_attention` checks event types, required fields, team names, example labels, and order. Invalid input raises `UnknownEventType`, `EventMissingField`, `EventOutOfOrder`, `UnknownTeam`, or `ExampleLabelMissing`.
