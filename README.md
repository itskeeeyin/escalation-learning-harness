# Escalation Learning Harness

**Start here:** [Open the live demo](https://escalation-learning-harness.insightfulfeast.chatgpt.site/) first, then the [scenarios](#scenarios) below. No account or installation required.

This project is a runnable demo of a fictional customer escalation, from the first report through recovery and verified follow-up.
It exists so the path from a single case to lessons, owners, and preventive action can be walked in a browser, with evidence and decisions kept in the open.
The evidence is synthetic, and this is an ongoing personal project, not a production service.

![Escalation learning loop with evidence inputs, reviewer decisions, verified outputs, and a proposed production feedback loop](docs/images/learning-loop.svg)

## Scenarios

Two example write-ups sit beside the interactive case. The figures are example data, and the customers in them are invented.

| | What it covers | |
| --- | --- | --- |
| <img width="240" alt="Example lesson attention: the created-to-held lifecycle, the 30-day hold, and the 14-day stall rule. Stamped EXAMPLE DATA." src="docs/images/lesson-attention-lifecycle.png"> <img width="240" alt="Example lesson velocity: the days-to-impact formula, cost of delay, and swimlanes. Stamped EXAMPLE DATA." src="docs/images/lesson-velocity-formula.png"> | **Lesson attention.** An example index that shows when a lesson stalls, and how long a verified lesson takes to become a measured customer outcome. | [Read more](docs/lesson-attention.md) |
| <img width="240" alt="Example swimlane of the escalation lane and the incident lane, with the handoff point. Stamped EXAMPLE DATA." src="docs/images/escalation-to-incident-swimlane.png"> <img width="240" alt="Example weekly funnel from tickets to escalations to incidents, highlighting cases that still need pattern review. Stamped EXAMPLE DATA." src="docs/images/escalation-to-incident-funnel.png"> | **Escalation to incident.** A one-off customer escalation in a fictional GPU cloud that grows into a multi-customer incident and is handed to incident management. | [Read more](docs/escalation-to-incident.md) |

Regenerate the figures with `python3 scripts/make_attention_charts.py`, `python3 scripts/make_charts.py`, and `python3 scripts/make_escalation_to_incident_charts.py` after `python3 -m pip install -r requirements-dev.txt`.

<details>
<summary>Why exportable JSON</summary>

The hosted demo's **Export JSON** button saves the current decision record as `{case_id}-learning-record.json`. After the Measure step, that file includes each lesson, its owner team, lifecycle dates, recurrence, and whether it held, plus `scorecard.inputs`, so the scorecard figures can be recalculated from the file.

Lesson attention has its own example files. `examples/lesson-attention.example.json` is the event stream. `lesson_metrics.score_attention` reads that file and records the stalled flags and the index. The checked-in `docs/images/lesson-attention.json` is that scored snapshot, so the stall rule can be run again from the raw events.

A saved file is a point-in-time record. Keeping two exports lets you compare lesson states, held counts, or stalled counts later. The same checked-in files are fixed inputs for the tests in this repository. The format is ordinary JSON, so another tool — a spreadsheet, a dashboard, a ticketing system, or a Slack workflow — can read the fields without retyping them. This project does not send the file to those tools, and it does not depend on one of them.

[How influence is measured](docs/measuring-influence.md) covers the lifecycle, the routing, the three metric groups, the 30–60 day baseline, and an [example systems mapping](systems-mapping.example.json) for reading the same fields from tools an organization already uses. That mapping names a common stack. It does not name a target organization. A planned handoff of verified lessons into Runbook Copilot is described there and is not built.

</details>

<details>
<summary>Stall rule and attention math</summary>

`lesson_metrics.is_stalled` flags a lesson that is open (not Done, not Held), not marked won't-do, and 14 or more days past its last milestone. The hold after verification is 30 days.

The example attention index is `0.4 × freshness + 0.3 × activity score + 0.3 × engagement score`, clamped to 0–100. Freshness is 100 on the day of the last milestone and falls in a straight line to 0 at the 14-day stall line. These figures are example data, not a live score. The full write-up, including the lifecycle and velocity figures, is in [Lesson attention](docs/lesson-attention.md).

</details>

The demo replays a fictional assessment-template discard and a separate launch-picker lookalike. The evidence is synthetic, and a single browser session role-plays the people making decisions. The hosted replay keeps decisions in your browser tab and requires no account or API key. Decisions made after the recorded Foundry runs are in [docs/DECISIONS.md](docs/DECISIONS.md).

A second page replays a recorded agent trace; the agent isn't called in the visitor's browser; the interactive case walk is unchanged. Each tool step on that trace shows the decision that selected it. When a maintainer has committed `traces/live/esc-1042-foundry.json`, the same page can also select that recorded Foundry run. The file on the page is a third fictional ESC-1042 recording: the small model omitted confidence on every turn, so the large model answered all 25 turns, cost $0.1163, and it stopped as `WrongCaseType` when `start_lookalike` was called on the ESC-1042 case. The live command is unchanged. `traces/live/esc-1042-foundry-run2.json` is the earlier $0.0034 run that stopped as `RepeatedGateLoop` after four parallel reads used case evidence ids. `traces/live/esc-1042-foundry-run1.json` is the small-model-only run that cost $0.0044 and stopped because the close gate held. The case walk does not change.

This repository is a verified escalation workflow whose next tool can now be chosen by a model, with approval-gated writes, crash-safe resume, and CI that scores the steps on a scripted model.

## Walk the case

1. **Engage.** Open the customer report. Run triage, inspect the discard event and rollout impact, then confirm P2. Priority comes from a fictional impact × urgency matrix: one blocked workflow is impact 2, and a deadline inside 24 hours is urgency 1, which maps to P2. See [how this flow maps to ITIL 4 practices](docs/itil-mapping.md).
2. **Coordinate.** Review the executive brief and customer draft. Try the unsupported restore claim to see the approval block. Approve supported wording, revise it, and watch the preview lock again until the new version is approved.
3. **Confirm recovery.** Replay Support's rebuild validation and the customer's acceptance. The customer moves to **Recovered**, the incident closes, and the linked problem stays **Open** in problem identification. Learning stays **Open**.
4. **Learn.** Run the RCA, recurrence, and routing stages. Two prior confirmed discard cases match. A similar launch-picker report is excluded because its mechanism is unverified. Problem control records the workaround and the root cause, so the case becomes a known error with a known error database entry. Handoffs are tagged functional (to a technical team) or hierarchical (up to management).
5. **Verify.** The problem is in error control. Corrective and preventive actions are change requests. Return Engineering’s incomplete submission, replay revised evidence, and verify that each change was effective before executive sign-off. Completion alone does not close the problem.
6. **Review recurrence.** Load both reports after closure. Keep the filter issue separate, then reopen preventive work for a confirmed repeat. Verify revised Engineering proof and executive sign-off again.
7. **Measure.** Read the influence scorecard. It compares an example baseline with this practice quarter, including acceptance, implementation, verification, and repeats for each owner team. Confirming the repeat moves the closed-lesson target off zero, and verifying the revised proof does not erase it. **Export JSON** saves the decision record, including the incident, the open-then-closed problem, the known error, the known error database entry, the change lifecycle, and where each handoff was routed.

[Open a screenshot of the live demo](docs/images/demo-preview.png) · [Read the demo walkthrough](docs/demo-guide.md)

## What each team owns

| Team | Follow-up in the replay |
| --- | --- |
| Engineering | Verify safeguards and regression coverage for irreversible discard |
| Product & Design | Test whether customers understand the warning before they confirm |
| Support | Publish and rehearse a decision tree for discarded drafts and missing templates |
| Customer Success | Record customer acceptance and check readiness for the next rollout |
| Documentation & Enablement | Publish safe draft-editing and rebuild guidance |
| Operations & Analytics | Measure confirmed repeat escalations per 100 draft edits |
| Executive leadership | Review residual risk after team verification and set the next review |

The escalation manager owns the case, confirms priority and recovery, approves the follow-up plan, and closes the learning record. Each action carries an owner, due date, evidence references, and an acceptance criterion. See the [roles and decisions visual](docs/images/main-players.svg).

## How influence is measured

![A lesson moves from created to held, and is routed to one of eight owner teams. The scorecard compares a baseline with what changed.](docs/images/measuring-influence.svg)

After the learning record closes, the Measure step opens an influence scorecard. Four of the follow-ups are lessons on this case: Engineering, Support, and Product management. Solutions architects, data center and hardware operations, field engineers, Customer Success, and technical account managers appear in the example quarter so those teams are visible. On this case, Customer Success, Operations, and executive sign-off stay as acceptance, measurement, and residual-risk review. The scorecard compares this example quarter with a baseline from three earlier example quarters, and reads each team for acceptance, time to accept, time to implement, verified share, and repeats. Every figure is synthetic. A repeat reopens the lesson, and the repeat still counts after the revised proof is verified.

The same issue type can also be read as a before/after pair: the raw counts before a lesson reached escalation management, the raw counts after, and the delta. That view is example data. It sits beside the quarter baseline and does not replace it. [Before and after](docs/lesson-impact.md) is the write-up.

The same example quarter can be read as lesson velocity and as lesson attention. Those charts are example data. [Lesson velocity](docs/lesson-velocity.md) and [Lesson attention](docs/lesson-attention.md) are the write-ups.

## Benefits and boundaries

![Expected benefits alongside the limits of the current demo](docs/images/benefits-and-limits.svg)

The replay demonstrates source-linked drafts, explicit recovery and closure decisions, and routing based on recurrence. The example reduction from **3 to 1 confirmed discards per 100 edits** is synthetic. A production pilot would measure repeat escalations, follow-up completion, and time to verified closure. The demo records a 30-day review commitment without scheduling it.

- [What changed and why](docs/iteration.md) compares the first release, review findings, and rerun results.
- [Design notes](docs/design.md) describe inputs, outputs, code structure, and proposed production work.
- [How this flow maps to ITIL 4 practices](docs/itil-mapping.md) names the incident, problem, known error, change, escalation, and measurement terms the demo is using. It is a mapping, not a certification or an adoption claim.
- [Demo walkthrough](docs/demo-guide.md) includes the main path and what to inspect at each decision.
- [Evaluation notes](docs/evaluation.md) explain what CI checks and what remains outside the test set.
- [Reliability notes](docs/reliability.md) record measured failure and recovery cases from the local harness.
- [Agent harness](docs/agent-harness.md) describes the tool loop, traces, resume, and the scripted model CI scores. The interactive case walk does not call a model.

## Tool adapters

The same fictional case can be replayed from labeled sample payloads for PagerDuty, Slack, ServiceNow, Salesforce, and Pylon. Inbound adapters parse those documented API shapes from fixtures. The Jira lesson collector reads a labeled sample issue unless `INTEGRATIONS_MODE=live`, and CI leaves that unset. Lessons for Engineering, Product, and Customer Success become proposed Jira tasks, a Slack status post, and ServiceNow work notes on the incident and the change request. The sample links the incident to the problem and the problem to the change request. Those writes stay proposed until a person approves them. A live send for Jira, Slack, or ServiceNow uses environment variables only after that approval, and the default is a dry run.

![Sample tool replay with inbound fixtures, the learning record, and proposed writes](docs/images/integrations.svg)

Nothing in that path signs in to a company instance. CI uses the fixtures only. [Tool adapters](docs/integrations.md) lists the public API fields, the environment variables a live send would need, and the approval rule. From a local checkout the replay is at [127.0.0.1:8796/integrations.html](http://127.0.0.1:8796/integrations.html) after `python3 serve.py`.

## Maintainer verification

These commands are optional. They check the fixtures on a machine that already has the repository. They are not required to use the hosted case.

GitHub Actions runs the Python checks below, installs Streamlit and the optional chart dependency, installs Inter, builds the lesson-velocity charts and the lesson-attention charts, then compares the generated browser replay with the Python scorecard. See the [workflow](.github/workflows/evals.yml). That comparison is maintainer verification. It is not a hosted evaluation panel. A local server is also optional: from a checkout, `python3 serve.py` listens on [127.0.0.1:8796](http://127.0.0.1:8796). Python 3.11 or newer and the standard library are enough for the demo and the checks above. matplotlib is an optional dependency for regenerating the lesson-velocity and lesson-attention charts (`requirements-dev.txt`). The attention charts also need the Inter font. Without matplotlib, those chart tests skip and the other checks still run. Node is needed only for the replay comparison. If that port is in use, pass `--port 8797`.

```sh
python3 assessment_check.py --copilot-path .
python3 -m unittest -v
python3 workflow_eval.py
python3 agent_eval.py
python3 -m agent --case ESC-1042 --model scripted --trace traces/esc-1042.json
python3 -m pip install -r requirements.txt
python3 -m pip install -r requirements-dev.txt
python3 scripts/make_charts.py
python3 scripts/make_attention_charts.py
```

`agent_eval.py` scores scripted trajectories, including a decision record on every tool step. The optional Foundry-compatible commands are documented in [agent harness](docs/agent-harness.md) and are not CI jobs. A routed maintainer run calls the small model first:

```sh
CRUSOE_API_KEY=... python3 -m agent --case ESC-1042 --model routed --trace traces/live/esc-1042-foundry.json
```

`CRUSOE_SMALL_MODEL` defaults to `nvidia/Nemotron-3.5-Lightning-30B-A3B` and `CRUSOE_LARGE_MODEL` to `zai-org/GLM-5.3`. The trace is marked `backend: foundry` and `live: true`, with the date, both model ids, and the price-card cost. The key is not written into the file. The [hosted demo](https://escalation-learning-harness.insightfulfeast.chatgpt.site/) is the `dist/` tree from `build_demo.py`. The eval workflow builds and checks that tree. It does not publish it. Details are in [agent harness](docs/agent-harness.md).

## Run the Streamlit demo

From a checkout with Python 3.11 or newer:

```sh
python3 -m pip install -r requirements.txt
streamlit run streamlit_app.py
```

`requirements.txt` installs Streamlit only. The app reads the case harness and the JSON files already in the repository. It does not call Foundry or any other network service.

The Streamlit Community Cloud entrypoint is `streamlit_app.py` on `main`. Community Cloud redeploys that file when `main` changes. The hosted page is the [Streamlit demo](https://escalation-learning-harness-ipqc6wimjb3kqghlzlgduj.streamlit.app).

## Prior work and license

The demo reuses the prior assessment workflow built on [Runbook Copilot](https://github.com/itskeeeyin/runbook-copilot/tree/d40faf4) and the golden-case approach from [Copilot Evals](https://github.com/itskeeeyin/copilot-evals/tree/60d8e98). The diagrams follow the visual style of those repos. See [MIT license and attribution](LICENSE).
