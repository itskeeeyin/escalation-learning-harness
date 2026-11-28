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

from agent.checklist import remaining_from_trace
from agent.failures import HARD_STOPS, TraceFileMissing, TraceMalformed
from agent.trace import SECRET

HARD_NAMES = {cls.__name__ for cls in HARD_STOPS}
COLUMNS = (
    "timestamp",
    "turn",
    "step",
    "actor",
    "call",
    "status",
    "failure_class",
    "message",
    "next_step",
    "routing_decision",
    "cost_usd",
    "duration_s",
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


def _call_summary(step):
    """tool(args) without call ids. Model rows read the nested tool call, not the raw envelope."""
    arguments = step.get("arguments") if isinstance(step.get("arguments"), dict) else {}
    calls = arguments.get("tool_calls") if step.get("kind") == "model" else None
    if isinstance(calls, list) and calls:
        parts = []
        for call in calls:
            if not isinstance(call, dict):
                continue
            name = call.get("name") or ""
            args = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
            body = ", ".join(f"{key}={args[key]}" for key in sorted(args) if key not in {"reason", "confidence"})
            parts.append(f"{name}({body})")
        return redact(" ".join(parts))
    name = _tool(step)
    body = ", ".join(
        f"{key}={arguments[key]}" for key in sorted(arguments) if key not in {"reason", "confidence", "tool_calls"}
    )
    return redact(f"{name}({body})" if name else "")


def audit_rows(trace, *, full_args=False):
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
        row = {
            "timestamp": step.get("timestamp") or "not recorded",
            "turn": turn,
            "step": step.get("index"),
            "actor": _actor(step),
            "call": _call_summary(step),
            "status": _status(failure),
            "failure_class": failure,
            "message": redact(step.get("result") or "") if failure else "",
            "next_step": redact(step.get("next_step")) if step.get("next_step") else "",
            "routing_decision": decision or "",
            "cost_usd": step.get("cost_usd") if step.get("cost_usd") is not None else "",
            "duration_s": step["latency_s"] if "latency_s" in step else "",
        }
        if full_args:
            row["args"] = redact(step.get("arguments") or {})
        rows.append(row)
    return rows


def open_obligations(trace):
    """Required steps that never succeeded. Names the steps, not only the stage."""
    remaining = remaining_from_trace(trace)
    if not remaining and (trace.get("outcome") or {}).get("completed") is True:
        return ["none"]
    return remaining or ["none"]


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
    lines = [json.dumps(row, sort_keys=True) for row in audit_rows(trace, full_args=True)]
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
