"""Short deterministic case-state block sent before each model turn."""

import hashlib

from agent.tools import next_step, step_already_done

PREFIX = "Case state."

ESC_1042 = (
    ("record_intake", {}),
    ("classify_priority", {"impact": 2, "urgency": 1}),
    ("confirm_priority", {}),
    ("record_handoff", {"team": "support", "escalation_type": "functional"}),
    ("record_handoff", {"team": "engineering", "escalation_type": "functional"}),
    ("record_handoff", {"team": "executive", "escalation_type": "hierarchical"}),
    ("approve_draft", {}),
    ("load_recovery_evidence", {}),
    ("confirm_recovery", {}),
    ("match_recurrence", {}),
    ("match_known_error", {}),
    ("run_learning", {}),
    ("approve_plan", {}),
    ("load_completion_evidence", {}),
    ("return_engineering_proof", {}),
    ("resubmit_engineering_proof", {}),
    *(
        ("verify_change", {"action_id": action_id})
        for action_id in ("ENG", "PROD", "SUP", "CS", "DOC", "OPS", "EXEC")
    ),
    ("propose_jira", {}),
    ("approve_write", {"proposal_index": 0}),
    ("execute_write", {"proposal_index": 0}),
    ("close_case", {}),
    ("complete_run", {}),
)

LOOKALIKE = (
    ("start_lookalike", {}),
    ("inspect_lookalike", {}),
    ("route_lookalike", {"decision": "separate"}),
    ("recover_lookalike", {}),
    ("complete_run", {}),
)


def label(name, args):
    if not args:
        return name
    body = ", ".join(f"{key}={args[key]}" for key in sorted(args))
    return f"{name}({body})"


def required_items(executor):
    if executor.harness.picker_stage:
        return LOOKALIKE
    return ESC_1042


def item_done(executor, name, args):
    """Whether this required step is already recorded. Propose stays distinct from a duplicate."""
    writes = executor.writes
    if name == "propose_jira":
        return any(item["proposal"].tool == "jira" for item in writes)
    if name == "approve_write":
        return any(item["proposal"].state == "approved" or item.get("receipt") for item in writes)
    if name == "execute_write":
        return any(item.get("receipt") for item in writes)
    if name == "start_lookalike":
        return bool(executor.harness.picker_stage)
    if name == "inspect_lookalike":
        return executor.harness.picker_stage in {"Evidence", "Routed", "Recovered"}
    if name == "route_lookalike":
        return executor.harness.picker_stage in {"Routed", "Recovered"}
    if name == "recover_lookalike":
        return executor.harness.picker_stage == "Recovered"
    return step_already_done(executor, name, args)


def checklist(executor):
    """Completed labels, remaining labels, and the one next tool."""
    done = []
    remaining = []
    for name, args in required_items(executor):
        text = label(name, args)
        if item_done(executor, name, args):
            done.append(text)
        else:
            remaining.append(text)
    nxt = next_step(executor)
    payload = {
        "done": done,
        "remaining": remaining,
        "next": {"tool": nxt["tool"], "args": nxt.get("args") or {}},
    }
    text = render_checklist(payload)
    payload["hash"] = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    payload["text"] = text
    return payload


def render_checklist(payload):
    done = " ".join(payload["done"]) or "none"
    remaining = " ".join(payload["remaining"]) or "none"
    nxt = payload["next"]
    nxt_text = label(nxt["tool"], nxt.get("args") or {})
    return f"{PREFIX} Done: {done}. Remaining: {remaining}. Next: {nxt_text}."


def publish_checklist(messages, executor):
    """Replace any earlier case-state note with the current one, at the end of the thread."""
    block = checklist(executor)
    kept = []
    for message in messages:
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str) and content.startswith(PREFIX):
            continue
        kept.append(message)
    kept.append({"role": "user", "content": block["text"]})
    messages[:] = kept
    return block


def remaining_from_trace(trace):
    """Required steps with no successful tool step. Does not invent harness state."""
    case_id = trace.get("case_id")
    items = LOOKALIKE if case_id == "ESC-1043" else ESC_1042
    done = set()
    for step in trace.get("steps") or []:
        if step.get("failure_class") or step.get("kind") == "model":
            continue
        name = step.get("name")
        args = step.get("arguments") if isinstance(step.get("arguments"), dict) else {}
        for required_name, required_args in items:
            if name != required_name:
                continue
            if all(args.get(key) == value for key, value in required_args.items()):
                done.add(label(required_name, required_args))
    return [label(name, args) for name, args in items if label(name, args) not in done]


def checklist_record(block):
    """Trace fields: hash plus the lists. The prompt text is not stored again."""
    return {
        "hash": block["hash"],
        "done": block["done"],
        "remaining": block["remaining"],
        "next": block["next"],
    }
