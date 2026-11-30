# Escalation Learning Harness

**Start here:** [Open the live demo](https://escalation-learning-harness.insightfulfeast.chatgpt.site/) first, then [how lessons are measured](#how-lessons-are-measured-velocity-and-attention) and the [escalation or incident](#escalation-or-incident-how-one-becomes-the-other) section below. No account or installation required.

This project is a runnable demo of a fictional customer escalation, from the first report through recovery and verified follow-up.
It exists so the path from a single case to lessons, owners, and preventive action can be walked in a browser, with evidence and decisions kept in the open.
The evidence is synthetic, and this is an ongoing personal project, not a production service.

## How lessons are measured: velocity and attention

- **Lesson velocity** is how long a verified lesson takes to become a measured customer outcome, and how that wait differs as the lesson moves through its milestones (created, routed, accepted, implemented, verified, held). [Lesson velocity](docs/lesson-velocity.md) is the write-up.
- **Lesson attention** flags a stalled lesson: open (not Done, not Held), not marked won't-do, and 14 or more days past its last milestone. The example index is `0.4 × freshness + 0.3 × activity score + 0.3 × engagement score`. The hold after verification is 30 days. [Lesson attention](docs/lesson-attention.md) is the write-up.
- These figures are example data, not a live score.

![Example lesson velocity: the days-to-impact formula, cost of delay, and swimlanes from the example file. Stamped example data.](docs/images/lesson-velocity-formula.png)

![Example lesson attention: the created-to-held lifecycle, the 30-day hold, the 14-day stall rule, and the four example artifacts. Stamped example data.](docs/images/lesson-attention-lifecycle.png)

![A lesson moves from created to held, and is routed to one of eight owner teams. The scorecard compares a baseline with what changed.](docs/images/measuring-influence.svg)

After the learning record closes, the Measure step opens an influence scorecard. Four of the follow-ups are lessons on this case: Engineering, Support, and Product management. Solutions architects, data center and hardware operations, field engineers, Customer Success, and technical account managers appear in the example quarter so those teams are visible. On this case, Customer Success, Operations, and executive sign-off stay as acceptance, measurement, and residual-risk review. The scorecard compares this example quarter with a baseline from three earlier example quarters, and reads each team for acceptance, time to accept, time to implement, verified share, and repeats. Every figure is synthetic. A repeat reopens the lesson, and the repeat still counts after the revised proof is verified.

The same issue type can also be read as a before/after pair: the raw counts before a lesson reached escalation management, the raw counts after, and the delta. That view is example data. It sits beside the quarter baseline and does not replace it. [Before and after](docs/lesson-impact.md) is the write-up.

The velocity and attention charts above are example data. Regenerate them with `python3 scripts/make_charts.py` and `python3 scripts/make_attention_charts.py` after `python3 -m pip install -r requirements-dev.txt`.

![Escalation learning loop with evidence inputs, reviewer decisions, verified outputs, and a proposed production feedback loop](docs/images/learning-loop.svg)

## Escalation or incident? How one becomes the other

An escalation and an incident are not the same thing. The table below is the distinction used in this project. The figures that follow are example data, and the customers in them are invented.

| | What it is | Who owns it |
| --- | --- | --- |
| **Escalation** | One customer's issue, raised above normal support because of impact, urgency, or account risk. | The escalation manager: evidence capture, customer communications, and executive updates. |
| **Incident** | A service-affecting problem that hits multiple customers or shared infrastructure, and is formally declared. | Incident management: restoration, the incident bridge, the status page, and broad communications. |

The handoff is triggered by two or more unrelated customers with the same signature, or by confirmed shared-infra evidence (same firmware, region, release, or GPU type). Child tickets are linked to the parent incident. The escalation manager stays on the case for key-account impact intake and executive updates.

Two example write-ups sit beside the interactive case.

| | What it covers | |
| --- | --- | --- |
| | **Lesson attention.** An example index that shows when a lesson stalls, and how long a verified lesson takes to become a measured customer outcome. | [Read more](docs/lesson-attention.md) |
| <img width="240" alt="Example swimlane of the escalation lane and the incident lane, with the handoff point. Stamped EXAMPLE DATA." src="docs/images/escalation-to-incident-swimlane.png"> <img width="240" alt="Example weekly funnel from tickets to escalations to incidents, highlighting cases that still need pattern review. Stamped EXAMPLE DATA." src="docs/images/escalation-to-incident-funnel.png"> | **Escalation to incident.** A one-off customer escalation in a fictional GPU cloud that grows into a multi-customer incident and is handed to incident management. | [Read more](docs/escalation-to-incident.md) |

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

## Benefits and boundaries

![Expected benefits alongside the limits of the current demo](docs/images/benefits-and-limits.svg)

The replay demonstrates source-linked drafts, explicit recovery and closure decisions, and routing based on recurrence. The example reduction from **3 to 1 confirmed discards per 100 edits** is synthetic. A production pilot would measure repeat escalations, follow-up completion, and time to verified closure. The demo records a 30-day review commitment without scheduling it.

- [How influence is measured](docs/measuring-influence.md) covers the lifecycle, the routing, the three metric groups, the 30–60 day baseline, and why the demo exports ordinary JSON.
- [What changed and why](docs/iteration.md) compares the first release, review findings, and rerun results.
- [Design notes](docs/design.md) describe inputs, outputs, code structure, and proposed production work.
- [How this flow maps to ITIL 4 practices](docs/itil-mapping.md) names the incident, problem, known error, change, escalation, and measurement terms the demo is using. It is a mapping, not a certification or an adoption claim.
- [Demo walkthrough](docs/demo-guide.md) includes the main path and what to inspect at each decision.
- [Evaluation notes](docs/evaluation.md) explain what CI checks and what remains outside the test set.
- [Reliability notes](docs/reliability.md) record measured failure and recovery cases from the local harness.
- [Agent harness](docs/agent-harness.md) describes the tool loop, traces, resume, and the scripted model CI scores. The interactive case walk does not call a model.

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
