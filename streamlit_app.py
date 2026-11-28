"""Streamlit replay of ESC-1042 and recorded traces. No network and no Foundry client."""

import html
import json
from pathlib import Path

import streamlit as st

from agent.audit import audit_rows, audit_summary, render_md
from agent.loop import run_scripted
from agent.score import happy_failures
from harness import DATA, Harness, ReviewError

ROOT = Path(__file__).resolve().parent
LIVE_DIR = ROOT / "traces" / "live"
PRIMARY_LIVE = "esc-1042-foundry.json"
PRIMARY_LABEL = "Recorded run on Crusoe Foundry"
REPO_URL = "https://github.com/itskeeeyin/escalation-learning-harness"
HARNESS_DOC = f"{REPO_URL}/blob/main/docs/agent-harness.md"

PAGE_CSS = """
<style>
html, body, [class*="css"], .stApp, .stMarkdown, .stMarkdown p {
  font-family: Inter, "Segoe UI", system-ui, sans-serif;
}
.stApp { background: #f6f7fb; }
.block-container { padding-top: 1.4rem; }
.esc-kicker {
  font-size: 0.72rem;
  letter-spacing: 0.12em;
  font-weight: 700;
  color: #4c6ef5;
  margin: 0 0 0.2rem;
}
.esc-card {
  background: #ffffff;
  border: 1px solid #e4e7f2;
  border-radius: 12px;
  padding: 0.9rem 1rem;
  margin: 0 0 0.75rem;
}
.esc-card h3 { margin: 0 0 0.35rem; font-size: 1rem; }
.esc-blue { border-top: 3px solid #4c6ef5; }
.esc-purple { border-top: 3px solid #7950f2; }
.esc-green { border-top: 3px solid #2f9e44; }
.esc-orange { border-top: 3px solid #f76707; }
.esc-error {
  background: #fff4e6;
  border: 1px solid #f76707;
  color: #9c4a00;
  border-radius: 10px;
  padding: 0.75rem 0.9rem;
  font-weight: 650;
}
</style>
"""


class TraceFileMissing(FileNotFoundError):
    """A named trace file is not in the repository."""


class TraceMalformed(ValueError):
    """A trace file is not usable JSON with a steps list."""


def case_walk():
    """Replay ESC-1042 with Harness.apply, the same rules build_demo.py enumerates."""
    harness = Harness()
    frames = [{"label": "Start", "command": None, "view": harness.view(), "error": None}]
    for label, command, action_id in _walk_commands():
        try:
            harness.apply(command, harness.revision, action_id)
            error = None
        except ReviewError as exc:
            error = f"{exc.failure_class}: {exc}"
        frames.append({
            "label": label,
            "command": command,
            "view": harness.view(),
            "error": error,
        })
        if error:
            break
    return frames


def _walk_commands():
    steps = [
        ("Open the customer report", "reveal", None),
        ("Confirm P2", "confirm_priority", None),
        ("Approve the customer draft", "approve", None),
        ("Replay the rebuild validation", "load_resolution", None),
        ("Confirm customer recovery", "confirm_recovery", None),
        ("Run the learning stages", "learn", None),
        ("Approve the follow-up plan", "approve_plan", None),
        ("Replay completion evidence", "load_proof", None),
        ("Return the incomplete Engineering proof", "return_proof", None),
        ("Resubmit the Engineering proof", "resubmit_proof", None),
    ]
    for row in DATA["actions"]:
        steps.append((f"Verify {row['id']}", "verify", row["id"]))
    steps.append(("Close the learning record", "close", None))
    return steps


def scripted_trace():
    """Load the scripted happy-path trace the demo build writes to disk."""
    trace = run_scripted("happy")
    failures = happy_failures(trace)
    trace["outcome"]["trajectory_failures"] = failures
    trace["outcome"]["trajectory_score"] = "passed" if not failures else "failed"
    return trace


def live_trace_names():
    """JSON files committed under traces/live, primary file first."""
    names = sorted(path.name for path in LIVE_DIR.glob("*.json") if path.is_file())
    ordered = []
    if PRIMARY_LIVE in names:
        ordered.append(PRIMARY_LIVE)
    ordered.extend(name for name in names if name != PRIMARY_LIVE)
    if PRIMARY_LIVE not in ordered:
        ordered.append(PRIMARY_LIVE)
    return ordered


def load_trace_file(path):
    """Read one trace. Missing and malformed files raise named errors."""
    path = Path(path)
    if not path.is_file():
        raise TraceFileMissing(f"{path.name} is not in the repository.")
    try:
        text = path.read_text(encoding="utf-8")
        payload = json.loads(text)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise TraceMalformed(f"{path.name} could not be read as JSON ({exc}).") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("steps"), list):
        raise TraceMalformed(f"{path.name} needs a JSON object with a steps list.")
    if "outcome" in payload and not isinstance(payload["outcome"], dict):
        raise TraceMalformed(f"{path.name} has an outcome that is not an object.")
    return payload


def load_live_trace(name):
    return load_trace_file(LIVE_DIR / name)


def trace_rows(trace):
    """One table row per step. routing_decision is included only when recorded."""
    rows = []
    for step in trace.get("steps") or []:
        if not isinstance(step, dict):
            raise TraceMalformed("A trace step is not an object.")
        routing = step.get("routing") if isinstance(step.get("routing"), dict) else {}
        decision = step.get("decision") if isinstance(step.get("decision"), dict) else {}
        routing_decision = step.get("routing_decision")
        if routing_decision is None:
            routing_decision = routing.get("routing_decision")
        if routing_decision is None:
            routing_decision = routing.get("escalation_reason")
        row = {
            "turn": step.get("index"),
            "model": routing.get("answered_by") or "",
            "tool": _tool_name(step, decision),
            "reason": decision.get("reason") or "",
            "confidence": _confidence(step, decision),
            "gate": step.get("failure_class") or "",
        }
        if routing_decision not in (None, ""):
            row["routing_decision"] = routing_decision
        rows.append(row)
    if any("routing_decision" in row for row in rows):
        for row in rows:
            row.setdefault("routing_decision", "")
    return rows


def trace_summary(trace):
    outcome = trace.get("outcome") if isinstance(trace.get("outcome"), dict) else {}
    totals = trace.get("totals") if isinstance(trace.get("totals"), dict) else {}
    prompt = int(totals.get("prompt_tokens") or 0)
    completion = int(totals.get("completion_tokens") or 0)
    stop = outcome.get("failure_class") or outcome.get("failure_message") or outcome.get("trajectory_score") or ""
    return {
        "completed": outcome.get("completed"),
        "stop_reason": stop,
        "tokens": prompt + completion,
        "cost_usd": totals.get("cost_usd"),
        "latency_s": totals.get("latency_s"),
    }


def stop_reason_text(summary):
    """Readable stop line. A finished run with no failure class is not a blank."""
    stop = str(summary.get("stop_reason") or "").strip()
    if stop:
        return stop
    if summary.get("completed"):
        return "none (run completed)"
    return "—"


def run_label(name):
    return PRIMARY_LABEL if name == PRIMARY_LIVE else name


def _tool_name(step, decision):
    if step.get("kind") == "tool":
        return step.get("name") or decision.get("tool") or ""
    return decision.get("tool") or step.get("name") or ""


def _confidence(step, decision):
    if decision.get("confidence") is not None:
        return decision["confidence"]
    arguments = step.get("arguments") if isinstance(step.get("arguments"), dict) else {}
    if arguments.get("confidence") is not None:
        return arguments["confidence"]
    calls = arguments.get("tool_calls")
    if isinstance(calls, list):
        for call in calls:
            if isinstance(call, dict):
                nested = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
                if nested.get("confidence") is not None:
                    return nested["confidence"]
    return ""


def _show_trace_error(exc):
    st.markdown(
        f'<div class="esc-error">{type(exc).__name__}: {exc}</div>',
        unsafe_allow_html=True,
    )


def _render_case():
    st.markdown('<p class="esc-kicker">CASE WALK</p>', unsafe_allow_html=True)
    st.header("ESC-1042")
    st.write(
        "This walk replays the fictional escalation with the same Harness rules the hosted case uses. "
        "Decisions below are the scripted reviewer path. Nothing here calls a model."
    )
    frames = case_walk()
    labels = [f"{index}. {frame['label']}" for index, frame in enumerate(frames)]
    choice = st.select_slider("Step", options=list(range(len(frames))), format_func=lambda index: labels[index])
    frame = frames[choice]
    view = frame["view"]
    executive = view.get("executive") or {}
    cols = st.columns(3)
    cols[0].metric("Stage", view.get("stage") or "")
    cols[1].metric("Case", view.get("case_id") or "")
    cols[2].metric("Revision", view.get("revision"))
    if frame["error"]:
        st.markdown(f'<div class="esc-error">{frame["error"]}</div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="esc-card esc-blue"><h3>{executive.get("status") or "Status"}</h3>'
        f'<p>Priority: {executive.get("priority") or ""}</p>'
        f'<p>{executive.get("decision") or ""}</p>'
        f'<p>Next: {executive.get("next") or ""}</p></div>',
        unsafe_allow_html=True,
    )
    evidence = [
        {"id": key, "detail": " · ".join(str(part) for part in value) if isinstance(value, list) else str(value)}
        for key, value in (view.get("evidence") or {}).items()
    ]
    st.subheader("Evidence")
    st.dataframe(evidence, hide_index=True, width="stretch")
    actions = view.get("actions") or []
    if actions:
        st.subheader("Follow-ups")
        st.dataframe(
            [
                {
                    "id": row.get("id"),
                    "team": row.get("team"),
                    "state": row.get("state"),
                    "title": row.get("title"),
                }
                for row in actions
            ],
            hide_index=True,
            width="stretch",
        )
    audit = view.get("audit") or []
    st.subheader("Audit")
    st.dataframe(
        [{"step": row.get("step"), "actor": row.get("actor"), "summary": row.get("summary")} for row in audit],
        hide_index=True,
        width="stretch",
    )


def _render_trace():
    st.markdown('<p class="esc-kicker">AGENT TRACE</p>', unsafe_allow_html=True)
    st.header("Recorded steps")
    st.write(
        "The scripted replay is produced by the same run_scripted path the demo build uses. "
        "Recorded run on Crusoe Foundry is the committed live trace. Other files in traces/live are earlier recordings of the same fictional case."
    )
    options = [("scripted", "Scripted replay")]
    for name in live_trace_names():
        label = run_label(name)
        options.append((name, label))
    labels = [label for _, label in options]
    picked = st.selectbox("Run", labels, index=0)
    key = options[labels.index(picked)][0]
    if key == PRIMARY_LIVE:
        st.caption("Recorded run on Crusoe Foundry. This file is a real live run (live: true) on the fictional ESC-1042 case.")
    try:
        trace = scripted_trace() if key == "scripted" else load_live_trace(key)
        rows = trace_rows(trace)
        summary = trace_summary(trace)
    except (TraceFileMissing, TraceMalformed) as exc:
        _show_trace_error(exc)
        return
    cols = st.columns(4)
    cols[0].metric("Completed", str(summary["completed"]))
    cols[1].metric("Tokens", f"{summary['tokens']:,}")
    cost = summary["cost_usd"]
    cols[2].metric("Cost", "—" if cost is None else f"${float(cost):.4f}")
    latency = summary["latency_s"]
    cols[3].metric("Latency", "—" if latency is None else f"{float(latency):.2f}s")
    st.markdown(
        f'<div class="esc-card esc-orange"><h3>Stop reason</h3>'
        f'<p>{html.escape(stop_reason_text(summary))}</p></div>',
        unsafe_allow_html=True,
    )
    st.dataframe(rows, hide_index=True, width="stretch")


def _render_about():
    st.markdown('<p class="esc-kicker">HOW IT WORKS</p>', unsafe_allow_html=True)
    st.header("How it works")
    st.markdown(
        f"The case walk calls `Harness.apply` for ESC-1042. "
        f"The agent page replays a scripted trace and the JSON files in `traces/live`. "
        f"Tool choice, gates, and the small-then-large routing record are described in "
        f"[the agent harness notes]({HARNESS_DOC}). "
        f"Source for this demo is [the repository]({REPO_URL})."
    )
    st.markdown(
        '<div class="esc-card esc-purple"><h3>What this page does</h3>'
        "<p>It reads files that are already in the checkout. "
        "It does not send a prompt, call Foundry, or use a key.</p></div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="esc-card esc-green"><h3>Case walk</h3>'
        "<p>Reviewer steps move the fictional case from the first report through recovery, "
        "learning, verification, and close.</p></div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="esc-card esc-orange"><h3>Traces</h3>'
        "<p>Each row is one recorded step: the turn, whether the small or large model answered, "
        "the tool, the reason, confidence when the trace stored it, the routing decision when present, "
        "and any gate or failure class.</p></div>",
        unsafe_allow_html=True,
    )


def main():
    st.set_page_config(page_title="ESC-1042 replay", page_icon="↻", layout="wide")
    st.markdown(PAGE_CSS, unsafe_allow_html=True)
    st.sidebar.markdown("**ESC-1042 replay**")
    st.sidebar.caption("Fictional case. Local files only.")
    section = st.sidebar.radio(
        "Section",
        ["Case walk", "Agent trace", "Audit log", "How it works"],
        label_visibility="collapsed",
    )
    if section == "Case walk":
        _render_case()
    elif section == "Agent trace":
        _render_trace()
    elif section == "Audit log":
        _render_audit()
    else:
        _render_about()


def _render_audit():
    st.markdown('<p class="esc-kicker">AUDIT LOG</p>', unsafe_allow_html=True)
    st.header("Audit log")
    st.write(
        "Each row is one recorded step for a support review: who acted, the tool and arguments, "
        "whether the step succeeded, and the next step when a recoverable error named one. "
        "Credential-shaped text is redacted in this view. The trace file is unchanged."
    )
    options = [("scripted", "Scripted replay")]
    for name in live_trace_names():
        options.append((name, run_label(name)))
    labels = [label for _, label in options]
    picked = st.selectbox("Trace", labels, index=0)
    key = options[labels.index(picked)][0]
    errors_only = st.checkbox("Errors only")
    try:
        trace = scripted_trace() if key == "scripted" else load_live_trace(key)
        rows = audit_rows(trace)
        summary = audit_summary(trace)
    except (TraceFileMissing, TraceMalformed) as exc:
        _show_trace_error(exc)
        return
    if errors_only:
        rows = [row for row in rows if row["status"] != "ok"]
    counts = summary["error_counts"]
    st.markdown(
        '<div class="esc-card esc-orange"><h3>Summary</h3>'
        f'<p>Completed: {html.escape(str(summary["completed"]))}</p>'
        f'<p>failure_class: {html.escape(str(summary["failure_class"] or "none"))}</p>'
        f'<p>Errors: {html.escape(", ".join(f"{name} {count}" for name, count in counts.items()) or "none")}</p>'
        f'<p>Open obligations: {html.escape("; ".join(summary["open_obligations"]))}</p></div>',
        unsafe_allow_html=True,
    )
    st.dataframe(rows, hide_index=True, width="stretch")
    filename = "audit-scripted.md" if key == "scripted" else f"audit-{Path(key).stem}.md"
    st.download_button("Download audit log", render_md(trace), file_name=filename, mime="text/markdown")


if __name__ == "__main__":
    main()
