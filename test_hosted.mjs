import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {advance, caseView} from "./dist/replay.mjs";

const graph = JSON.parse(readFileSync(new URL("./dist/case.json", import.meta.url)));
const report = JSON.parse(readFileSync(process.argv[2]));
assert.equal(report.passed, report.total);
const timestamp = "2026-01-01T00:00:00+00:00";
const stripTimes = events => events.map(({at, step, ...event}) => event);

for (const replay of report.cases) {
  let state = {node: 0, revision: 0, version: 0, audit: [], reviews: []};
  for (const step of replay.steps) {
    const [command, target] = step.command.split(":");
    const apply = () => advance(graph, state, command, target, state.revision, timestamp);
    const label = `${replay.id} / ${step.command}`;
    if (step.error) {
      assert.throws(apply, error => error.message === step.error, label);
    } else {
      const next = apply();
      assert.deepEqual(stripTimes(next.audit.slice(state.audit.length)), stripTimes(step.events), label);
      state = next;
    }
    const view = caseView(graph, state);
    assert.equal(view.stage, step.actual.stage, label);
    if (replay.id === "reopen_and_reclose_confirmed_repeat" && step.command === "close") {
      assert.equal(view.records.incident.state, "closed", label);
      assert.equal(view.records.problem.state, "closed", label);
      assert.equal(view.records.problem.phase, "error_control", label);
      assert.equal(view.records.known_error.status, "permanent_fix_verified", label);
      assert.equal(view.records.known_error_database.length, 1, label);
      assert.ok(view.changes.length >= 6 && view.changes.every(row => row.state === "closed"), label);
      assert.ok(view.handoffs.some(row => row.escalation === "functional"), label);
      assert.ok(view.handoffs.some(row => row.escalation === "hierarchical"), label);
      assert.equal(view.triage.triage.priority, "P2", label);
      assert.equal(view.triage.triage.impact, "2", label);
      assert.equal(view.triage.triage.urgency, "1", label);
    }
    assert.equal(view.recovered, step.actual.recovered, label);
    for (const event of view.audit) {
      for (const source of event.sources) assert.ok(view.evidence[source], `${label} / ${source}`);
    }
  }
}
console.log(`Browser replay matches Python for ${report.cases.length} cases.`);

const catalog = JSON.parse(readFileSync(new URL("./dist/live-runs.json", import.meta.url)));
const live = catalog.runs.filter(run => run.live);
assert.equal(live.length, 12);
const current = catalog.runs.find(run => run.current);
assert.equal(current.id, "12");
assert.equal(current.label, "Run 12 · Recorded run on Crusoe Foundry");
assert.equal(current.file, "agent-trace-live.json");
const liveTrace = JSON.parse(readFileSync(new URL("./dist/agent-trace-live.json", import.meta.url)));
assert.equal(liveTrace.live, true);
assert.equal(liveTrace.outcome.completed, current.summary.completed);
assert.equal(liveTrace.outcome.failure_class ?? null, current.summary.failure_class ?? null);
const run1 = catalog.runs.find(run => run.id === "1");
assert.equal(run1.summary.failure_class, "CloseBeforeVerification");
assert.equal(run1.summary.small, 21);
assert.equal(run1.summary.large, 0);
const audits = JSON.parse(readFileSync(new URL("./dist/audit-catalog.json", import.meta.url)));
const run12 = audits.runs["12"];
assert.ok(run12.rows.length > 0);
assert.match(run12.rows[0].timestamp, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
assert.ok(audits.runs["1"].rows.some(row => row.timestamp === "not recorded"));
assert.ok(run12.rows.some(row => String(row.call).includes("(")));
assert.ok(!JSON.stringify(run12.rows).includes("tool_calls"));
const page = readFileSync(new URL("./dist/agent-trace.html", import.meta.url), "utf8");
assert.match(page, /Recorded run on Crusoe Foundry/);
assert.match(page, /real Crusoe Foundry/);
assert.doesNotMatch(page, /on fictional data/);
const auditPage = readFileSync(new URL("./dist/audit.html", import.meta.url), "utf8");
assert.match(auditPage, /Errors only/);
assert.match(auditPage, /Download CSV/);
assert.match(auditPage, /Download JSONL/);
assert.match(auditPage, /TraceFileMissing/);
console.log("Hosted run catalog and audit log are present.");
