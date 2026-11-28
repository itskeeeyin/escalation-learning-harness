"""Build a static replay of the synthetic case using the Python workflow as its rules."""
import copy
import json
from pathlib import Path

from agent.audit import audit_rows, audit_summary, load_trace
from agent.failures import TraceFileMissing, TraceMalformed
from agent.loop import run_scripted
from agent.score import happy_failures
from harness import DATA, Harness, ReviewError
from integrations.replay import cross_tool_replay

ROOT = Path(__file__).resolve().parent
COMMANDS = (
    "reveal", "confirm_priority", "approve", "revise", "inject_restore", "original",
    "load_resolution", "confirm_recovery", "learn", "approve_plan", "load_proof", "close",
    "start_picker", "inspect_picker", "route_picker", "route_as_discard", "recover_picker",
    "return_proof", "resubmit_proof",
)
ACTIONS = [(command, None) for command in COMMANDS] + [
    ("verify", row["id"]) for row in DATA["actions"]
] + [("load_signal", key) for key in DATA["review_signals"]] + [
    ("decide_signal", choice) for choice in ("separate", "repeat")
]


def replay_graph():
    """Enumerate the reachable states, leaving counters and history to the browser."""
    states, nodes, indexes = [], [], {}
    values, value_indexes = [], {}

    def intern(value):
        key = json.dumps(value, sort_keys=True)
        if key not in value_indexes:
            value_indexes[key] = len(values)
            values.append(value)
        return value_indexes[key]

    def add_state(state):
        state.revision = 0
        state.audit = []
        version = state.triage.version
        decision = state.triage.audit[-1] if state.triage.audit else None
        if decision and decision["version"] == version:
            state.triage.audit = [{**decision, "version": 1, "timestamp": None}]
        else:
            state.triage.audit = []
        state.triage.version = int(bool(version))
        view = state.view()
        key = json.dumps(view, sort_keys=True)
        if key not in indexes:
            indexes[key] = len(states)
            states.append(state)
            nodes.append({"view": {name: intern(value) for name, value in view.items()}, "next": {}})
        return indexes[key]

    add_state(Harness())
    for index, current in enumerate(states):
        for command, action_id in ACTIONS:
            key = f"{command}:{action_id}" if action_id else command
            candidate = copy.deepcopy(current)
            try:
                candidate.apply(command, candidate.revision, action_id)
            except ReviewError as error:
                nodes[index]["next"][key] = str(error)
                continue
            events = [
                {name: event[name] for name in ("actor", "summary", "sources")}
                for event in candidate.audit
            ]
            version_delta = candidate.triage.version - current.triage.version
            nodes[index]["next"][key] = [add_state(candidate), version_delta, events]
    return {"values": values, "nodes": nodes}


def _model_split(trace):
    small = large = 0
    for step in trace.get("steps") or []:
        if step.get("kind") != "model":
            continue
        who = (step.get("routing") or {}).get("answered_by")
        if who == "large":
            large += 1
        else:
            small += 1
    return small, large


def _summary(trace):
    outcome = trace.get("outcome") or {}
    totals = trace.get("totals") or {}
    small, large = _model_split(trace)
    return {
        "completed": outcome.get("completed"),
        "failure_class": outcome.get("failure_class"),
        "cost_usd": totals.get("cost_usd"),
        "turns": totals.get("model_turns"),
        "small": small,
        "large": large,
    }


def live_run_sources():
    """Run 12 is the current live file. Runs 1–11 keep their saved names."""
    live = ROOT / "traces" / "live"
    rows = []
    for number in range(1, 12):
        rows.append((str(number), live / f"esc-1042-foundry-run{number}.json", False))
    rows.append(("12", live / "esc-1042-foundry.json", True))
    return rows


def demo_catalog(scripted):
    """Index plus redacted audit rows. The browser does not re-read secrets out of the raw trace."""
    runs = [{
        "id": "scripted",
        "label": "Scripted replay",
        "file": "agent-trace.json",
        "live": False,
        "current": False,
        "summary": _summary(scripted),
    }]
    audits = {"scripted": {"summary": audit_summary(scripted), "rows": audit_rows(scripted)}}
    failures = []
    for number, path, current in live_run_sources():
        label = "Run 12 · Recorded run on Crusoe Foundry" if current else f"Run {number}"
        entry = {
            "id": number,
            "label": label,
            "file": "agent-trace-live.json" if current else f"traces/{path.name}",
            "live": True,
            "current": current,
        }
        try:
            trace = load_trace(path)
        except TraceFileMissing as exc:
            entry["error"] = {"failure_class": "TraceFileMissing", "message": str(exc)}
            failures.append(entry)
            runs.append(entry)
            continue
        except TraceMalformed as exc:
            entry["error"] = {"failure_class": "TraceMalformed", "message": str(exc)}
            failures.append(entry)
            runs.append(entry)
            continue
        entry["summary"] = _summary(trace)
        runs.append(entry)
        audits[number] = {"summary": audit_summary(trace), "rows": audit_rows(trace)}
    return {"runs": runs}, {"runs": audits}, failures


def build():
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    html = (ROOT / "web/index.html").read_text()
    html = html.replace('href="/style.css"', 'href="./style.css"')
    html = html.replace('<script defer src="/app.js"></script>', '<script type="module" src="./app.js"></script>')
    html = html.replace("LOCAL PRACTICE", "INTERACTIVE DEMO")
    html = html.replace(
        "Synthetic case, simulated evidence, and local reviewer decisions.",
        "Fictional case. Decisions stay in this browser tab.",
    )
    html = html.replace(
        '<div><a href="/integrations.html">Sample tool replay</a> · <a href="/agent-trace.html">Recorded agent trace</a> · <a href="/audit.html">Audit log</a> · '
        '<a href="https://github.com/itskeeeyin/runbook-copilot">',
        '<div><a href="./integrations.html">Sample tool replay</a> · <a href="./agent-trace.html">Recorded agent trace</a> · <a href="./audit.html">Audit log</a> · '
        '<a href="https://github.com/itskeeeyin/escalation-learning-harness">Source code</a> · '
        '<a href="https://github.com/itskeeeyin/escalation-learning-harness/blob/main/docs/demo-guide.md">'
        'Walkthrough</a> · <a href="https://github.com/itskeeeyin/escalation-learning-harness/blob/main/docs/iteration.md">'
        'What changed</a> · <a href="https://github.com/itskeeeyin/runbook-copilot">',
    )
    (dist / "index.html").write_text(html, encoding="utf-8")
    (dist / "style.css").write_bytes((ROOT / "web/style.css").read_bytes())
    app = (ROOT / "web/app.js").read_text()
    start = app.index('  const method = command ?')
    end = app.index('    render();', start)
    app = app[:start] + (
        '  app.setAttribute("aria-busy", "true");\n'
        '  try {\n'
        '    view = await hostedSession(command, id, view?.revision);\n'
    ) + app[end:]
    (dist / "app.js").write_text('import {hostedSession} from "./replay.mjs";\n\n' + app, encoding="utf-8")
    (dist / "replay.mjs").write_bytes((ROOT / "hosted/replay.mjs").read_bytes())
    graph = replay_graph()
    (dist / "case.json").write_text(json.dumps(graph, separators=(",", ":")), encoding="utf-8")
    page = (ROOT / "web/integrations.html").read_text(encoding="utf-8")
    page = page.replace('href="/style.css"', 'href="./style.css"')
    page = page.replace('href="/agent-trace.html"', 'href="./agent-trace.html"')
    page = page.replace('href="/audit.html"', 'href="./audit.html"')
    (dist / "integrations.html").write_text(page, encoding="utf-8")
    trace_page = (ROOT / "web/agent-trace.html").read_text(encoding="utf-8")
    trace_page = trace_page.replace('href="/style.css"', 'href="./style.css"')
    trace_page = trace_page.replace('href="/integrations.html"', 'href="./integrations.html"')
    trace_page = trace_page.replace('href="/audit.html"', 'href="./audit.html"')
    trace_page = trace_page.replace('href="/">', 'href="./index.html">')
    (dist / "agent-trace.html").write_text(trace_page, encoding="utf-8")
    audit_page = (ROOT / "web/audit.html").read_text(encoding="utf-8")
    audit_page = audit_page.replace('href="/style.css"', 'href="./style.css"')
    audit_page = audit_page.replace('href="/agent-trace.html"', 'href="./agent-trace.html"')
    audit_page = audit_page.replace('href="/">', 'href="./index.html">')
    (dist / "audit.html").write_text(audit_page, encoding="utf-8")
    trace = run_scripted("happy")
    failures = happy_failures(trace)
    trace["outcome"]["trajectory_failures"] = failures
    trace["outcome"]["trajectory_score"] = "passed" if not failures else "failed"
    (dist / "agent-trace.json").write_text(json.dumps(trace), encoding="utf-8")
    catalog, audits, failures = demo_catalog(trace)
    (dist / "live-runs.json").write_text(json.dumps(catalog), encoding="utf-8")
    (dist / "audit-catalog.json").write_text(json.dumps(audits), encoding="utf-8")
    tracedir = dist / "traces"
    tracedir.mkdir(exist_ok=True)
    for number, path, current in live_run_sources():
        if not path.is_file():
            continue
        target = dist / "agent-trace-live.json" if current else tracedir / path.name
        target.write_bytes(path.read_bytes())
    if failures:
        print("Trace files missing from the catalog: " + ", ".join(item["id"] for item in failures))
    (dist / "integrations.json").write_text(
        json.dumps(cross_tool_replay(DATA["actions"])), encoding="utf-8"
    )
    print(f"Generated {len(graph['nodes'])} reachable states.")


if __name__ == "__main__":
    build()
