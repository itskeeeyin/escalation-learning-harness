"""Render a saved agent trace as a support-team audit log.

    python3 -m agent.audit traces/live/esc-1042-foundry.json --format md
"""

import argparse
import csv
import io
import json
import sys
from collections import Counter
from pathlib import Path

from agent.failures import HARD_STOPS, TraceFileMissing, TraceMalformed
from agent.trace import SECRET

HARD_NAMES = {cls.__name__ for cls in HARD_STOPS}
COLUMNS = (
    "timestamp",
    "turn",
    "step",
    "actor",
    "tool",
    "args",
    "status",
    "failure_class",
    "message",
    "next_step",
    "routing_decision",
    "cost_usd",
)


def redact(value):
    """Replace credential-shaped text. The original trace file is not modified."""
    text = value if isinstance(value, str) else json.dumps(value, default=str, sort_keys=True)
    return SECRET.sub("[redacted]", text)


def load_trace(path):
    path = Path(path)
    if not path.is_file():
        raise TraceFileMissing(f"{path} is not a trace file.")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise TraceMalformed(f"{path.name} could not be read as JSON ({exc}).") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("steps"), list):
        raise TraceMalformed(f"{path.name} needs a JSON object with a steps list.")
    for step in payload["steps"]:
        if not isinstance(step, dict):
            raise TraceMalformed(f"{path.name} has a step that is not an object.")
    if "outcome" in payload and not isinstance(payload["outcome"], dict):
        raise TraceMalformed(f"{path.name} has an outcome that is not an object.")
    return payload


def _status(failure_class):
    if not failure_class:
        return "ok"
    if failure_class in HARD_NAMES:
        return "hard stop"
    return "recoverable error"


def _actor(step):
    routing = step.get("routing") if isinstance(step.get("routing"), dict) else {}
    answered = routing.get("answered_by")
    if answered in {"small", "large"}:
        return f"{answered} model"
    if step.get("kind") == "model":
        return "model"
    return "harness"


def _tool(step):
    decision = step.get("decision") if isinstance(step.get("decision"), dict) else {}
    if step.get("kind") == "tool":
        return step.get("name") or decision.get("tool") or ""
    return decision.get("tool") or step.get("name") or ""


def audit_rows(trace):
    recorded = trace.get("recorded_on") or ""
    turn = 0
    rows = []
    for step in trace["steps"]:
        if step.get("kind") == "model":
            turn += 1
        routing = step.get("routing") if isinstance(step.get("routing"), dict) else {}
        decision = routing.get("routing_decision")
        if decision is None:
            decision = routing.get("escalation_reason")
        failure = step.get("failure_class") or ""
        rows.append({
            "timestamp": step.get("timestamp") or recorded,
            "turn": turn,
            "step": step.get("index"),
            "actor": _actor(step),
            "tool": _tool(step),
            "args": redact(step.get("arguments") or {}),
            "status": _status(failure),
            "failure_class": failure,
            "message": redact(step.get("result") or "") if failure else "",
            "next_step": redact(step.get("next_step")) if step.get("next_step") else "",
            "routing_decision": decision or "",
            "cost_usd": step.get("cost_usd") if step.get("cost_usd") is not None else "",
        })
    return rows


def open_obligations(trace):
    """Unfinished work still visible on the trace outcome."""
    outcome = trace.get("outcome") if isinstance(trace.get("outcome"), dict) else {}
    items = []
    if outcome.get("known_error") in (None, ""):
        items.append("known error is not recorded")
    state = outcome.get("incident_state") or outcome.get("stage")
    if state and state != "Closed":
        items.append(f"case stage is {state}")
    writes = outcome.get("write_states")
    if isinstance(writes, list):
        for index, item in enumerate(writes):
            if not isinstance(item, dict):
                continue
            receipt = item.get("receipt") if isinstance(item.get("receipt"), dict) else None
            if receipt is None or receipt.get("network") is not False:
                items.append(f"write {index} has no dry-run receipt")
    if not items and outcome.get("completed") is True:
        return ["none"]
    return items or ["none recorded on the outcome"]


def audit_summary(trace):
    outcome = trace.get("outcome") if isinstance(trace.get("outcome"), dict) else {}
    counts = Counter(
        step.get("failure_class")
        for step in trace["steps"]
        if step.get("failure_class")
    )
    return {
        "completed": outcome.get("completed"),
        "failure_class": outcome.get("failure_class"),
        "error_counts": dict(sorted(counts.items())),
        "open_obligations": open_obligations(trace),
    }


def render_md(trace):
    rows = audit_rows(trace)
    summary = audit_summary(trace)
    lines = [
        "# Audit log",
        "",
        f"Case `{trace.get('case_id') or ''}` · run `{trace.get('run_id') or ''}` · recorded {trace.get('recorded_on') or ''}.",
        "",
        "| " + " | ".join(COLUMNS) + " |",
        "| " + " | ".join("---" for _ in COLUMNS) + " |",
    ]
    for row in rows:
        cells = [str(row[name]).replace("|", "\\|").replace("\n", " ") for name in COLUMNS]
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend([
        "",
        "## Summary",
        "",
        f"- Completed: {summary['completed']}",
        f"- failure_class: {summary['failure_class']}",
        "- Error counts: " + ", ".join(f"{name} {count}" for name, count in summary["error_counts"].items()),
        "- Open obligations: " + "; ".join(summary["open_obligations"]),
        "",
    ])
    return "\n".join(lines)


def render_jsonl(trace):
    lines = [json.dumps(row, sort_keys=True) for row in audit_rows(trace)]
    lines.append(json.dumps({"summary": audit_summary(trace)}, sort_keys=True))
    return "\n".join(lines) + "\n"


def render_csv(trace):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS)
    writer.writeheader()
    writer.writerows(audit_rows(trace))
    return buffer.getvalue()


def render(trace, fmt):
    if fmt == "jsonl":
        return render_jsonl(trace)
    if fmt == "csv":
        return render_csv(trace)
    if fmt == "md":
        return render_md(trace)
    raise TraceMalformed(f"Unknown audit format {fmt}.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--format", choices=("md", "jsonl", "csv"), default="md")
    args = parser.parse_args(argv)
    try:
        text = render(load_trace(args.trace), args.format)
    except (TraceFileMissing, TraceMalformed) as exc:
        print(f"{exc.failure_class}: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(text)
    if not text.endswith("\n"):
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
