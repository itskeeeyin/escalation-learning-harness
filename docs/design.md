# Design notes

## Purpose

A customer recovery decision answers whether the affected workflow is usable again. That decision closes the incident. A learning closure decision answers whether owners delivered the follow-up and whether it was effective. The linked problem stays open until that second decision. [How this flow maps to ITIL 4 practices](itil-mapping.md) is the term guide for walking a team through the same stages. It is a mapping of this demo, not a certification and not a statement that a team has adopted ITIL.

## Evidence in and records out

| Inputs | How the demo uses them | Outputs |
| --- | --- | --- |
| Customer report, discard event, rollout deadline and worksheet availability | Estimate impact and check that the event concerns this draft | Priority recommendation, rebuild plan, customer and executive drafts |
| Product guidance and draft claims | Validate the supported recovery path and bind approval to a draft version | Approved customer preview or a blocked claim with a reason |
| Rebuild validation and customer acceptance | Show the reviewer why recovery can be confirmed | Customer recovery decision |
| RCA review and earlier incident records | Separate the discard event from the prompt design and match the confirmed mechanism on the same product surface | Cause and contributing factor, prior matches, excluded near miss |
| Team action catalog and simulated completion evidence | Route work, present acceptance criteria, and collect role-played decisions | Assigned and verified actions, executive decision, recurrence review commitment |
| Session decisions and evidence IDs | Preserve the order of workflow events | Downloadable JSON decision record, including the incident, problem, known error, known error database entry, change requests, and functional or hierarchical handoffs |

The fictional customer is **Example Privacy Team**, case **ESC-1042**. Support validates the rebuilt template against 18 required questions and both routing paths. The customer accepts the outcome. The review treats the discard as the direct cause of the missing draft and identifies incomplete warning copy as a contributing design factor observed on a test copy. It leaves the scope of previously launched assessments open.

## Approval and evidence gates

- The workflow validates the wording and citations before exposing a preview. Approval applies to the displayed draft version. Editing that version requires approval again.
- The reviewer can confirm recovery after seeing Support validation and customer acceptance alongside an approved draft. Recovery unlocks RCA and routing.
- Routing uses the team catalog. Product and Operations actions in this fixture require at least two prior matches. The general match rule requires a confirmed mechanism and the same product surface.
- The reviewer approves the proposed plan before the harness assigns its actions. Verification requires an assigned action and loaded completion evidence. Executive verification follows the other team verifications.
- Closure requires every assigned action to be verified effective. A corrective or preventive change that is only implemented fails as EffectivenessUnconfirmed, and the problem stays open. The 30-day replay reopens Engineering and executive verification only when the same product surface and mechanism are confirmed. Earlier proof remains available under its original evidence ID. The incident stays closed.

The [hosted demo](https://escalation-learning-harness.insightfulfeast.chatgpt.site/) replays the reachable states generated from the Python rules. The browser checks the case revision and keeps the decision record in the current tab. The local Python server checks revisions and holds sessions in memory. In both versions, one person plays the reviewer roles and can export decisions and evidence references as JSON.

## Where to look in the code

| File | Responsibility |
| --- | --- |
| [command_center/workflow.py](../command_center/workflow.py) | Triage, claim validation, and version-specific approval from the earlier assessment demo |
| [command_center/cases.json](../command_center/cases.json) | Synthetic intake scenarios and paraphrased public product guidance |
| [harness.py](../harness.py) | Recovery, recurrence, routing, action verification, and closure rules |
| [itil.py](../itil.py) | Example impact × urgency matrix, problem phases, known error, change lifecycle, and handoff tags |
| [scenario.json](../scenario.json) | Synthetic history, recovery evidence, team catalog, and completion evidence |
| [serve.py](../serve.py) | Local HTTP interface and in-memory browser sessions |
| [web/](../web/) | Replay UI, evidence viewer, executive brief, influence scorecard, and JSON export |
| [measurement.py](../measurement.py), [measurement.json](../measurement.json) | Example baseline, lesson lifecycle, routing, and scorecard math |
| [lesson_impact.py](../lesson_impact.py), [examples/lesson-impact.example.json](../examples/lesson-impact.example.json) | Example before/after pairs for one issue type, split on the day a lesson reached escalation management. Raw sides and deltas. Does not replace the quarter baseline. See [before and after](lesson-impact.md). |
| [scripts/make_escalation_to_incident_charts.py](../scripts/make_escalation_to_incident_charts.py), [scripts/make_incident_graph_chart.py](../scripts/make_incident_graph_chart.py), [examples/escalation-to-incident.example.json](../examples/escalation-to-incident.example.json) | Example escalation-to-incident figures, drawn with open-diagram: swimlane, weekly funnel, and incident graph. PNG export uses cairosvg, not Chrome. See [escalation to incident](escalation-to-incident.md). |
| [scripts/make_process_diagrams.py](../scripts/make_process_diagrams.py) | Process overview SVGs, drawn with open-diagram: the learning loop, how influence is measured, who owns each decision, benefits and current limits, and the sample tool replay. |
| [scripts/make_charts.py](../scripts/make_charts.py), [examples/lesson-velocity.example.json](../examples/lesson-velocity.example.json) | Example lesson-velocity charts: swimlanes, impact versus effort, and days to impact by team. These stay as matplotlib data charts. See [lesson velocity](lesson-velocity.md). |
| [scripts/make_attention_charts.py](../scripts/make_attention_charts.py), [examples/lesson-attention.example.json](../examples/lesson-attention.example.json) | Example lesson-attention charts: portfolio view, weekly series, and stalled artifacts. Scores come from `lesson_metrics`. See [lesson attention](lesson-attention.md). |
| [systems-mapping.example.json](../systems-mapping.example.json) | Example of reading the same fields from tools an organization already uses. Not a live connection, and not a named company |
| [assessment_golden.json](../assessment_golden.json), [test_harness.py](../test_harness.py), and [test_reliability.py](../test_reliability.py) | Golden assessment scenarios, workflow guards, and local HTTP failure/recovery cases |
| [workflow_cases.json](../workflow_cases.json) and [workflow_eval.py](../workflow_eval.py) | Replay scorecard for incomplete proof, separate routing, and reopening after a confirmed repeat |
| [integrations/](../integrations/) | Offline adapters for PagerDuty, Slack, ServiceNow, Salesforce, Pylon, and Jira. The Jira lesson collector defaults to a fixture. Writes stay proposed until approved. See [integrations.md](integrations.md). |
| [agent/](../agent/) | Tool loop over the same harness and adapters. CI uses a scripted model. See [agent-harness.md](agent-harness.md). |

## Proposed production design

| Workstream | Current replay | Proposed pilot |
| --- | --- | --- |
| Intake | Two scripted paths and a fixed set of post-closure reports | Read approved case and product signals with stable record IDs and redacted customer data |
| Reasoning | Deterministic stages and a small historical set | Use a larger, independently reviewed case set with confirmed matches, lookalikes, and contradictory evidence |
| Decision authority | One reviewer plays every role | Authenticate decision-makers and enforce ownership and approval roles at each gate |
| Work tracking | Fixture-based action catalog and simulated proof | Use approved, retry-safe ticket creation and link actual changes, tests, and customer acceptance |
| Trace and review | Session records with JSON export | Persist decision history, assign review dates, and reopen follow-up when recurrence exceeds the agreed threshold |
| Measurement | Example scorecard computed from the decision record and a fictional quarter history. See [measuring influence](measuring-influence.md). | Agree definitions, tag from day one, and compare each metric with its baseline. Read the fields from the systems already in use. See [systems-mapping.example.json](../systems-mapping.example.json). |

A verified training lesson is planned to open a reviewed runbook pull request, with new eval questions for the confirmed mechanism and for the near miss that must stay excluded. [Measuring influence](measuring-influence.md) describes that path. It is not built.

The interactive demo and the hosted case replay do not call a model. A separate recorded trace replays a scripted run. An optional maintainer command can post to an OpenAI-compatible endpoint; CI does not. The repository does not sign in to a CRM, messaging, or ticketing system. In the hosted demo, a reload preserves progress in the same tab. Restart practice case clears the current replay. The local Python server clears its sessions on restart. The recurrence review is recorded as a commitment, and follow-up actions are simulated. A pilot would first compare model choices and rules against human-reviewed cases and agree on who can approve each transition.
