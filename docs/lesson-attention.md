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

![Example lifecycle from created to held, the 30-day hold, the 14-day stall rule, and the four example artifacts. Stamped example data.](images/lesson-attention-lifecycle.png)

## Stall rule

`lesson_metrics.is_stalled` flags a lesson that is open (not Done, not Held), not marked won't-do, and 14 or more days past its last milestone. The hold after verification is 30 days. Stalled and won't-do remain flags, not states. These rules are example defaults. They are not a live score.

The same example quarter can also be read as lesson velocity: how long a verified lesson takes to become a measured customer outcome. The figure below is example data. [Lesson velocity](lesson-velocity.md) is the full write-up.

![Example days-to-impact formula, cost of delay, and swimlanes from the example file. Stamped example data.](images/lesson-velocity-formula.png)

## Example index

`lesson_metrics` scores the other artifacts. Defaults are configurable: stall line 14 days, activity target 8, team target 5, new-collaborator target 2, weights 0.4 / 0.3 / 0.3.

Freshness is 100 on the day of the last milestone and falls in a straight line to 0 at the stall line. Activity score is the activity-event count divided by the activity target, capped at 100. Engagement score is the average of two capped shares: distinct teams divided by the team target, and new collaborators divided by the collaborator target. The index is `0.4 × freshness + 0.3 × activity score + 0.3 × engagement score`, clamped to 0–100.

A bad weight, target, or date raises `AttentionConfigInvalid` or `AttentionInputInvalid`. A handoff whose function is not in the map raises `UnknownHandoffFunction`. A handoff whose team does not match the map raises `HandoffTeamMismatch`.

## Example file

`examples/lesson-attention.example.json` is labeled example data. The people in it are invented. It is the event stream. `lesson_events.load_attention` checks event types, required fields, team names, example labels, and order. Invalid input raises `UnknownEventType`, `EventMissingField`, `EventOutOfOrder`, `UnknownTeam`, or `ExampleLabelMissing`. `lesson_metrics.score_attention` reads that file and records the stalled flags and the index. The checked-in [lesson-attention.json](images/lesson-attention.json) is that scored snapshot, so the stall rule can be run again from the raw events.

## Graph export

`lesson_graph` reads that loaded file and writes three text files: a Cypher script, a GraphML file, and a short analysis. Attention scores stay in `lesson_metrics`. The graph copies each handoff's function string and the team recorded on that event.

The files are example data. The Cypher is a text export for a person to read. This project runs no graph server, including Neo4j, and the export opens no connection.

| Node | What it is |
| --- | --- |
| Artifact | One lessons-learned artifact |
| Person | A name on an event: actor, owner, mention, or watcher |
| Team | The team recorded for that person on the event |
| Function | The handoff's function string, kept even when two functions share a team |

Each artifact node also carries the state, lifecycle, and the stalled, won't-do, and done flags already on the loaded record.

| Relationship | From | To | When |
| --- | --- | --- | --- |
| `ACTED_ON` | person | artifact | a stored event |
| `MEMBER_OF` | person | team | the team recorded for that person |
| `OWNS` | person | artifact | `owner_assigned` |
| `ASSIGNED` | person | person | the actor names a different owner |
| `HANDED_TO` | artifact | function | `handoff` |
| `CARRIED_BY` | function | team | the team on that handoff event |
| `MENTIONED` | person | person | `mention` |
| `WATCHES` | person | artifact | `watcher_added` |
| `JOINED` | person | artifact | derived `collaborator_join` |
| `LINKS` | artifact | artifact | `link_added` whose link is another artifact id in the same file |

On `owner_assigned`, the team is the owner's team. The actor does not pick up that team from this event alone. A `link_added` value that is not an artifact id in the file stays off the graph. The stored event is still an `ACTED_ON` relationship.

Centrality and communities use the undirected simple graph: one link when any relationship runs in either direction. Degree centrality is the number of neighbors divided by one less than the number of nodes. Betweenness is the share of shortest paths that pass through the node, from 0 to 1. Communities come from label propagation. Nodes are visited in sorted order, and a tie goes to the smaller label, so the same file yields the same groups. Connected components are reported beside the communities. On the checked-in example the simple graph falls into four components, one around each artifact.

An unlabeled record raises `UnlabeledGraphRecord`. A missing actor, team, date, event id, or other field the export needs raises `GraphRecordIncomplete`. A repeated event id raises `DuplicateGraphEvent`. A value that is not text, a number, or a boolean raises `GraphValueUnexportable`. An empty file raises `EmptyLessonGraph`. Label propagation that does not settle raises `CommunityDidNotSettle`.

```sh
python3 -m lesson_graph --out /tmp/lesson-graph
```

That writes `lesson-graph.cypher`, `lesson-graph.graphml`, and `lesson-graph.analysis.json`. Each file says it is example data. The people in them are invented.

A Jira changelog, comments, and watchers can be read into these events by the collector described in [Tool adapters](integrations.md). That collector does not score this index.

## Example charts

Three charts read that file through `lesson_events.load_attention`. The portfolio view and the stalled chart use `lesson_metrics.score_attention`. The weekly series calls `lesson_metrics.score_artifact` at each week ending. The script does not recompute the index. Done and Held stay unscored. These figures are example data. They are not a live score.

A week has no index while any milestone on an artifact is still after that week. `score_artifact` rejects that date. Those weeks are labeled `later milestone still ahead` in the export, and the chart marks them "no index" instead of inventing a number. Once an artifact's last milestone is on or before the week, it joins the mean. Held and Done stay unscored.

The page is light and the type is Inter. A missing Inter install stops with `AttentionChartFontMissing`. A missing example file stops with `AttentionChartInputInvalid`.

```sh
python3 -m pip install -r requirements-dev.txt
python3 scripts/make_attention_charts.py
```

**Portfolio view.** One row per example artifact. The boxes are freshness, activity, engagement, and the index.

![Example portfolio of lesson attention. Four artifacts, with freshness, activity, engagement, and the index. The held artifact is not scored. Stamped example data.](images/lesson-attention-portfolio.svg)

**Weekly series.** Milestone, activity, and new-collaborator counts for each week, and the mean index for artifacts that can be scored that week.

![Example weekly attention series. Early weeks are marked no index. Stamped example data.](images/lesson-attention-weekly.svg)

**Stalled artifacts.** Open examples whose last milestone is at least 14 days before the as-of date. A won't-do artifact is not stalled.

![Example stalled artifacts, days since the last milestone, with the 14-day stall line. Stamped example data.](images/lesson-attention-stalled.svg)

The same run writes [lesson-attention-scores.csv](images/lesson-attention-scores.csv), [lesson-attention-weekly.csv](images/lesson-attention-weekly.csv), and [lesson-attention.json](images/lesson-attention.json).
