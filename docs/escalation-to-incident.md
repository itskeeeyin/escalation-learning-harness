# Escalation to incident

This page walks a fictional GPU cloud example: a one-off customer escalation that grows into a multi-customer incident and is handed to incident management. It sits beside the [interactive case](../README.md). It does not replace that case, and it is not wired into the hosted demo.

All names, tickets, times, and counts on this page are example data. The customers are invented. This is not a report of live escalations, and it is not a production workflow.

## Escalation or incident? How one becomes the other

An escalation and an incident are not the same thing. An escalation is one customer's issue, raised above normal support because of impact, urgency, or account risk. The escalation manager owns it: evidence capture, customer communications, and executive updates. An incident is a service-affecting problem that hits multiple customers or shared infrastructure, and is formally declared. Incident management owns restoration, the incident bridge, the status page, and broad communications.

The handoff is triggered by two or more unrelated customers with the same signature, or by confirmed shared-infra evidence (same firmware, region, release, or GPU type). Child tickets are linked to the parent incident. The escalation manager stays on the case for key-account impact intake and executive updates.

![Example swimlane of the escalation lane and the incident lane, with the handoff point and the time to detect the pattern. Stamped example data.](images/escalation-to-incident-swimlane.png)

![Example weekly funnel from tickets to escalations to incidents, highlighting the escalations that still need pattern review. Stamped example data.](images/escalation-to-incident-funnel.png)

![Example incident graph. Related tickets cluster on a shared component node (firmware, region, release, and GPU type) and link to parent incident INC-441. The unlinked missed early ticket TCK-18390 is shown apart. Stamped example data.](images/escalation-to-incident-graph.png)

Regenerate the figures from [escalation-to-incident.example.json](../examples/escalation-to-incident.example.json):

```sh
python3 -m pip install -r requirements-dev.txt
python3 scripts/make_escalation_to_incident_charts.py
python3 scripts/make_incident_graph_chart.py
```

The page is light and the type is Inter (bundled with open-diagram). The figures are drawn with open-diagram and rasterized with cairosvg. Chrome is not used; a hung headless Chrome run is `ChromeHeadlessDidNotFinish`. A missing open-diagram install stops with `OpenDiagramMissing`. A missing cairosvg install stops with `CairoSvgMissing`. A missing or unlabeled example file stops with `IncidentChartInputInvalid` or `IncidentGraphUnlabeled`.

`lesson_graph.incident_graph_from_example` builds the graph from the same example file. Linked tickets with a complete signature cluster on one shared component node and are children of INC-441. TCK-18390 stays unlinked and off the component because shared-infra fields were not captured. A missing incident id stops with `IncidentNodeMissing`. Missing shared-infra fields stop with `SharedComponentMissing`. An unlabeled file stops with `IncidentGraphUnlabeled`. A missing or incomplete ticket list stops with `IncidentGraphIncomplete`. The file, the graph, and the figure are example data.

## The example in brief

On 16 Nov 2026, Helio Labs reports that distributed training jobs stall with a peer-to-peer link timeout after about 40 minutes. The escalation, ESC-2108, captures firmware, region, release, and GPU type, then asks whether anyone else is seeing this. No other open ticket matches yet.

That afternoon QuantaForge, an unrelated customer, opens a ticket with the same signature on the same shared infrastructure: NIC firmware `nic-fw-4.2.7`, region `us-west-a`, release `cluster-image-2026.11.12`, and GPU type `gpu-type-80g`. That is the pattern-detection trigger. Incident INC-441 is declared 8 hours and 21 minutes (8h 21m) after the first report.

`lesson_metrics.time_to_detect_pattern` computes that wait from the first linked customer ticket to the incident declaration in [escalation-to-incident.example.json](../examples/escalation-to-incident.example.json). For INC-441 the result is 8h 21m. The earlier missed ticket TCK-18390 is not the first report: it was closed as isolated and is not linked to the incident. A missing first-report timestamp stops with `FirstReportTimestampMissing`. A missing declaration timestamp stops with `IncidentDeclaredTimestampMissing`. A declaration that precedes the first report stops with `IncidentDeclaredBeforeFirstReport`. An unlabeled or malformed example file stops with `PatternDetectInputInvalid`. The file and the result are example data.

A third invented customer, Rivermark Bio, joins after the incident is already open. Impact is fed to the bridge. A proposal to reboot every node in the region is rejected because it would kill training jobs that are not confirmed affected. Restoration is a targeted drain and a firmware rollback, then each account confirms recovery. The retro, a week later, measures time to detect the pattern, names a missed early signal, and tracks actions to evidence with a 14-day no-recurrence window.

## Roles

The handoff splits ownership. It does not move the escalation manager off the case.

| Role | Owns |
| --- | --- |
| Incident manager | Restoration, the incident bridge, the status page, and broad communications |
| Escalation manager | Key-account impact intake, executive updates, and per-account confirmation after restoration |

Child tickets stay linked to the parent incident: TCK-18421, TCK-18467, and TCK-18502 under INC-441, with ESC-2108 linked as well.

## Six phases

### 1. Single escalation

One customer, evidence capture, and an "anyone else seeing this?" search.

Helio Labs opens TCK-18421 at 08:14. ESC-2108 is opened at 09:40. The escalation record stores the symptom and the shared-infra fields. At 10:05 the anyone-else search of open tickets finds no other match. The missing match is still a useful negative: the case stays a single-customer escalation until a second signature or shared-infra evidence appears.

### 2. Pattern detection

The trigger in this example is either of:

- two or more unrelated customers with the same signature, or
- confirmed shared-infra evidence (same firmware, region, release, or GPU type)

Both are present at 16:10, when QuantaForge's TCK-18467 matches Helio Labs on the symptom and on every shared-infra field. The case is no longer a one-off.

### 3. Handoff to incident management

At 16:35 the escalation manager hands INC-441 a short package:

- the symptom
- the affected customers so far
- the evidence
- what has been ruled out (a customer-side script error, a single rack power event, a regional network partition)
- the hypothesis: this NIC firmware revision on this cluster image drops peer-to-peer links under sustained all-reduce traffic

The incident manager takes restoration, the bridge, the status page, and broad communications. The escalation manager keeps key-account intake and executive updates. The open tickets are linked as children of the parent incident.

### 4. During the incident

New impact is fed to the bridge. Rivermark Bio opens TCK-18502 at 18:02 and is linked immediately.

At 17:10 a blanket reboot of every node in `us-west-a` is proposed. That workaround is rejected. A region-wide reboot would kill in-progress training jobs for customers who are not yet confirmed affected. The accepted path is a targeted drain of the affected image and a rollback of `nic-fw-4.2.7`.

### 5. Restoration and per-account confirmation

Restoration is recorded at 22:40. Confirmation is per account, not a single all-clear: Helio Labs at 23:05, QuantaForge at 23:18, and Rivermark Bio at 23:41.

### 6. Retro

The retro on 23 Nov 2026 looks at three things.

**Time to detect the pattern.** First report at 08:14, incident declared at 16:35, 8 hours and 21 minutes (8h 21m). A later change can compute that interval from the example file; this page only records the two timestamps and the worked result.

**Missed early signals.** TCK-18390, opened the evening before for Helio Labs, was closed as isolated. Firmware, region, release, and GPU type were not captured, so the morning anyone-else search could not match it.

**Actions tracked to evidence, with a no-recurrence window.** Each action names its evidence and a 14-day window that starts at restoration:

| Action | Evidence | Owner |
| --- | --- | --- |
| Require firmware, region, release, and GPU type on every distributed-training timeout ticket before it can be closed as isolated | TCK-18390, TCK-18421 | Support |
| The anyone-else search must query those shared-infra fields, not only the customer-visible symptom | ESC-2108, TCK-18390 | Escalation management |
| Record rejected workarounds that would interrupt running training jobs, and keep the targeted drain path in the incident notes | INC-441 | Incident management |

The 14-day window is an example review period. It is not a service target.

## Weekly funnel

The second figure is a separate example week, not only INC-441. In that week there are 300 tickets, 28 escalations, and 5 incidents. The 23 escalations that did not become incidents still need pattern review: a single-customer escalation can be the first report of a later incident, as ESC-2108 was here.

Those counts are invented. They are here so the shape of the funnel is visible.

## What this write-up is not

This write-up is not a claim that the workflow is ready for production use.

## Example file

`examples/escalation-to-incident.example.json` is labeled example data. The people and customers in it are invented. `scripts/make_escalation_to_incident_charts.py` and `scripts/make_incident_graph_chart.py` load that file for the figures. `lesson_graph.incident_graph_from_example` builds the incident graph from the same file. Invalid or unlabeled input raises `IncidentChartInputInvalid` or `IncidentGraphUnlabeled`.
