"""Trace records. Sample data only. Secret-looking text is a hard stop."""

import json
import re
from datetime import datetime, timezone

from agent.failures import SecretInTrace

FICTIONAL = "Fictional sample. Not a customer or employee record."
SECRET = re.compile(
    r"(sk-[A-Za-z0-9]{8,})|(Bearer\s+[A-Za-z0-9._\-]{8,})|(api[_-]?key)|(CRUSOE_API_KEY)|(\"Authorization\")",
    re.IGNORECASE,
)


def assert_no_secrets(text):
    if SECRET.search(text):
        raise SecretInTrace("Trace or checkpoint text looks like a credential and was not stored.")


def short_text(value, limit=240):
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    text = " ".join(text.split())
    if len(text) > limit:
        return text[: limit - 3] + "..."
    return text


def new_trace(run_id, case_id, backend, *, live=False, models=None, recorded_on=None):
    trace = {
        "sample": True,
        "fictional": FICTIONAL,
        "run_id": run_id,
        "case_id": case_id,
        "backend": backend,
        "live": bool(live),
        "steps": [],
        "totals": {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost_usd": 0.0,
            "model_turns": 0,
            "latency_s": 0.0,
        },
        "outcome": {},
    }
    if models:
        trace["models"] = models
    if recorded_on:
        trace["recorded_on"] = recorded_on
    return trace


def add_step(trace, **fields):
    step = {
        "index": len(trace["steps"]),
        "kind": fields["kind"],
        "name": fields.get("name"),
        "arguments": fields.get("arguments") or {},
        "result": short_text(fields["result"]) if fields.get("result") is not None else None,
        "failure_class": fields.get("failure_class"),
        "tokens": fields.get("tokens") or 0,
        "cost_usd": fields.get("cost_usd") or 0,
        "latency_s": round(float(fields.get("latency_s") or 0), 6),
        "network": fields.get("network"),
        "timestamp": fields.get("timestamp") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if fields.get("decision") is not None:
        step["decision"] = fields["decision"]
    if fields.get("routing") is not None:
        step["routing"] = fields["routing"]
    if fields.get("next_step") is not None:
        step["next_step"] = fields["next_step"]
    if fields.get("checklist") is not None:
        step["checklist"] = fields["checklist"]
    trace["steps"].append(step)
    return step


def redact_messages(messages):
    rendered = json.dumps(messages)
    assert_no_secrets(rendered)
    return json.loads(rendered)


def dumps_trace(trace):
    text = json.dumps(trace, indent=2, sort_keys=True)
    assert_no_secrets(text)
    return text
