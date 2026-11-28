"""Ask the model, run one tool, checkpoint, and repeat.

``apply`` on the harness remains the only workflow state change. Hard gates
stop the run after they are written on the trace. Policy gates stay on the
trace so a later step can choose a different tool.
"""

import json
from datetime import date
from pathlib import Path

from integrations.base import WriteProposal

from agent.checklist import checklist_record, publish_checklist
from agent.checkpoint import dumps_checkpoint, export_harness, load_checkpoint
from agent.failures import (
    HARD_STOPS,
    AgentFailure,
    CostBudgetExceeded,
    CaseIncomplete,
    DuplicateProposal,
    EffectivenessUnconfirmed,
    ModelNoToolCall,
    ObligationsOpen,
    PolicyGate,
    PostCloseCallIgnored,
    RepeatedGateLoop,
    SkipIntake,
    StepAlreadyDone,
    StepBudgetExceeded,
    UnknownTool,
    WriteAlreadyApproved,
)
from agent.model import ScriptedModel
from agent.scripts import SCRIPT_CASE, SCRIPTS
from agent.tools import PUBLISHED_STEP_CAP, Registry, ToolExecutor
from agent.trace import add_step, dumps_trace, new_trace, redact_messages

SYSTEM = (
    "You are running a fictional escalation practice case. "
    "Choose the next tool. Sample records are labeled sample true. "
    "Do not invent customers, and do not send writes before they are approved. "
    "Every tool call needs a one-line reason and a confidence from 0 to 1. "
    "Put them in the message as 'reason: ...' and 'confidence: 0.8', "
    "or pass optional tool arguments named reason and confidence. "
    "Those two arguments are removed before the tool runs. "
    "You may also add 'alternatives:' (comma-separated tools you ruled out) and 'relied_on:' (the gate or evidence). "
    "Make one tool call per turn unless the calls are independent reads. "
    "Example: call read_case_evidence with arguments reason 'The case evidence ids come before classification.' and confidence 0.8. "
    "confidence is a number from 0 to 1. A numeric string, a percent, or high, medium, or low is accepted. "
    "Required order for ESC-1042: confirm priority, record the Support and Engineering functional handoffs and the executive hierarchical handoff, approve the draft, confirm recovery, match_recurrence, then match_known_error before any other case-path tool, verify every required change including EXEC, propose and approve and dry-run the customer update, close_case, then complete_run. "
    "Do not call a tool again after that step is already complete. "
    "complete_run is rejected until every one of those is done. "
    "Engineering verification order is return_engineering_proof, then resubmit_engineering_proof, then verify_change for ENG. "
    "verify_change before the resubmit is rejected and names resubmit_engineering_proof."
)


def assistant_wire(turn):
    """OpenAI chat tool-call message. Arguments are a JSON string."""
    return {
        "role": "assistant",
        "content": turn.text or "",
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(call.arguments, sort_keys=True),
                },
            }
            for call in turn.tool_calls
        ],
    }


def tool_wire(call, content):
    return {"role": "tool", "tool_call_id": call.id, "content": content}


def problem_state(executor):
    view = executor.harness.view()
    if view["case_id"] == "ESC-1043":
        return "separate_lookalike"
    stage = view["stage"]
    if stage == "Closed":
        return "closed"
    if stage == "Verify":
        return "known_error" if executor.known_error else "fix_in_progress"
    if stage == "Learn":
        return "root_cause_analysis"
    return "investigation"


def build_outcome(executor, *, completed, failure=None):
    view = executor.harness.view()
    actions = view["actions"]
    verified = bool(actions) and all(row.get("state") == "Verified" for row in actions)
    priority = executor.priority or {}
    return {
        "priority": priority.get("priority"),
        "impact": priority.get("impact"),
        "urgency": priority.get("urgency"),
        "escalation_types": dict(executor.handoffs),
        "incident_state": view["stage"],
        "problem_state": problem_state(executor),
        "known_error": executor.known_error,
        "kedb": list(executor.kedb),
        "write_states": executor.export_writes(),
        "effectiveness": "verified" if verified else "unconfirmed",
        "case_id": view["case_id"],
        "completed": completed,
        "failure_class": failure.failure_class if failure else None,
        "failure_message": str(failure) if failure else None,
        "step_cap": PUBLISHED_STEP_CAP,
    }


def _restore_writes(executor, rows):
    executor.writes = []
    for row in rows:
        executor.writes.append({
            "proposal": WriteProposal(
                tool=row["tool"], operation=row["operation"], summary=row["summary"],
                request=row["request"], state=row["state"],
            ),
            "receipt": row.get("receipt"),
        })


class AgentLoop:
    def __init__(self, model, *, case_id, script_name, checkpoint_path=None, step_budget=PUBLISHED_STEP_CAP, cost_budget=1.0):
        self.model = model
        self.case_id = case_id
        self.script_name = script_name
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path else None
        self.step_budget = step_budget
        self.cost_budget = cost_budget
        self.registry = Registry()
        self.executor = ToolExecutor()
        self.run_id = f"{case_id}-{script_name}"
        models = None
        recorded_on = None
        if getattr(model, "live", False):
            models = {
                "small": getattr(model, "small_model_id", None),
                "large": getattr(model, "large_model_id", None),
            }
            recorded_on = date.today().isoformat()
        self.trace = new_trace(
            self.run_id, case_id, model.name, live=getattr(model, "live", False),
            models=models, recorded_on=recorded_on,
        )
        self.messages = [{"role": "system", "content": SYSTEM}]
        self.completed = False
        self.gate_streak = {}

    def resume(self):
        if self.checkpoint_path is None or not self.checkpoint_path.exists():
            return False
        payload = load_checkpoint(self.checkpoint_path)
        if payload["run_id"] != self.run_id or payload["backend"] != self.model.name:
            from agent.failures import ResumeStateCorrupt
            raise ResumeStateCorrupt("Checkpoint does not match this run.")
        if payload["trace"].get("outcome", {}).get("failure_class") or payload["trace"].get("outcome", {}).get("completed"):
            self.trace = payload["trace"]
            self.completed = True
            return True
        self.trace = payload["trace"]
        self.messages = payload["messages"]
        self.executor.harness = payload["harness_obj"]
        _restore_writes(self.executor, payload["writes"])
        extra = payload["executor"]
        self.executor.priority = extra.get("priority")
        self.executor.known_error = extra.get("known_error")
        self.executor.recurrence_matched = bool(extra.get("recurrence_matched"))
        self.executor.kedb = list(extra.get("kedb") or [])
        self.executor.handoffs = dict(extra.get("handoffs") or {})
        self.model.index = payload["script_index"]
        return True

    def checkpoint(self):
        payload = {
            "run_id": self.run_id,
            "case_id": self.case_id,
            "backend": self.model.name,
            "script": self.script_name,
            "step_index": self.trace["totals"]["model_turns"],
            "script_index": getattr(self.model, "index", 0),
            "messages": redact_messages(self.messages),
            "harness": export_harness(self.executor.harness),
            "writes": self.executor.export_writes(),
            "trace": self.trace,
            "totals": self.trace["totals"],
            "executor": {
                "priority": self.executor.priority,
                "known_error": self.executor.known_error,
                "recurrence_matched": self.executor.recurrence_matched,
                "kedb": self.executor.kedb,
                "handoffs": self.executor.handoffs,
            },
        }
        if self.checkpoint_path is not None:
            self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
            self.checkpoint_path.write_text(dumps_checkpoint(payload), encoding="utf-8")
        return payload

    def finish(self, *, completed, failure=None):
        self.completed = completed
        self.trace["outcome"] = build_outcome(self.executor, completed=completed, failure=failure)
        self.checkpoint()
        return self.trace

    def run(self, *, stop_after=None):
        schemas = self.registry.schemas()
        while not self.completed:
            turns = self.trace["totals"]["model_turns"]
            if stop_after is not None and turns >= stop_after:
                return self.finish(completed=False)
            if turns >= self.step_budget:
                failure = StepBudgetExceeded(
                    f"Stopped at the published step cap of {self.step_budget} model turns."
                )
                add_step(self.trace, kind="gate", name="step_budget", result=str(failure), failure_class=failure.failure_class)
                return self.finish(completed=False, failure=failure)
            if self.trace["totals"]["cost_usd"] > self.cost_budget:
                failure = CostBudgetExceeded(
                    f"Stopped because cost {self.trace['totals']['cost_usd']} exceeded {self.cost_budget}."
                )
                add_step(self.trace, kind="gate", name="cost_budget", result=str(failure), failure_class=failure.failure_class)
                return self.finish(completed=False, failure=failure)

            def on_retry(message, delay):
                add_step(
                    self.trace, kind="retry", name="model", result=message,
                    failure_class="ModelRetry",
                )

            state = publish_checklist(self.messages, self.executor)
            try:
                if isinstance(self.model, ScriptedModel):
                    turn = self.model.complete(self.messages, schemas)
                else:
                    turn = self.model.complete(self.messages, schemas, on_retry=on_retry)
            except AgentFailure as exc:
                add_step(self.trace, kind="gate", name="model", result=str(exc), failure_class=exc.failure_class)
                return self.finish(completed=False, failure=exc)

            self.trace["totals"]["model_turns"] += 1
            self.trace["totals"]["prompt_tokens"] += turn.prompt_tokens
            self.trace["totals"]["completion_tokens"] += turn.completion_tokens
            self.trace["totals"]["cost_usd"] = round(self.trace["totals"]["cost_usd"] + turn.cost_usd, 6)
            self.trace["totals"]["latency_s"] = round(self.trace["totals"]["latency_s"] + turn.latency_s, 6)
            _add_model_usage(self.trace, turn.routing)
            add_step(
                self.trace, kind="model", name=self.model.name,
                arguments={"tool_calls": [call.as_dict() for call in turn.tool_calls]},
                result=turn.text or ",".join(call.name for call in turn.tool_calls),
                tokens=turn.prompt_tokens + turn.completion_tokens,
                cost_usd=turn.cost_usd, latency_s=turn.latency_s,
                decision=turn.decision, routing=turn.routing,
                checklist=checklist_record(state),
            )
            if self.trace["totals"]["cost_usd"] > self.cost_budget:
                failure = CostBudgetExceeded(
                    f"Stopped because cost {self.trace['totals']['cost_usd']} exceeded {self.cost_budget}."
                )
                add_step(self.trace, kind="gate", name="cost_budget", result=str(failure), failure_class=failure.failure_class)
                return self.finish(completed=False, failure=failure)
            if not turn.tool_calls:
                failure = ModelNoToolCall("The model returned text and no tool call.")
                add_step(self.trace, kind="gate", name="model", result=str(failure), failure_class=failure.failure_class)
                self.messages.append({"role": "assistant", "content": turn.text})
                return self.finish(completed=False, failure=failure)

            self.messages.append(assistant_wire(turn))
            turn_hits = set()
            for call in turn.tool_calls:
                if self.executor.harness.stage == "Closed" and call.name != "complete_run":
                    note = PostCloseCallIgnored(
                        f"{call.name} arrived after close. This run is the closed case. "
                        "Call complete_run. ESC-1043 is a separate run."
                    )
                    add_step(
                        self.trace, kind="tool", name=call.name, arguments=call.arguments,
                        result=str(note), failure_class=note.failure_class,
                        decision=_tool_decision(turn.decision, call.name),
                    )
                    self.messages.append(tool_wire(call, str(note)))
                    return self.finish(completed=True)
                try:
                    result = self.registry.call(self.executor, call.name, call.arguments)
                except AgentFailure as exc:
                    add_step(
                        self.trace, kind="gate" if isinstance(exc, HARD_STOPS) else "tool",
                        name=call.name, arguments=call.arguments, result=str(exc),
                        failure_class=exc.failure_class,
                        decision=_tool_decision(turn.decision, call.name),
                        next_step=getattr(exc, "next_step", None),
                    )
                    self.messages.append(tool_wire(call, str(exc)))
                    if isinstance(exc, (PolicyGate, UnknownTool, ObligationsOpen, CaseIncomplete, EffectivenessUnconfirmed, SkipIntake, WriteAlreadyApproved, DuplicateProposal, StepAlreadyDone)):
                        turn_hits.add((call.name, exc.failure_class))
                        if hasattr(self.model, "note_outcome"):
                            self.model.note_outcome(exc.failure_class)
                        continue
                    return self.finish(completed=False, failure=exc)
                network = False if call.name == "execute_write" else None
                add_step(
                    self.trace, kind="tool", name=call.name, arguments=call.arguments,
                    result=result, network=network,
                    decision=_tool_decision(turn.decision, call.name),
                )
                self.messages.append(tool_wire(call, result))
                if hasattr(self.model, "note_outcome"):
                    self.model.note_outcome(None)
                if call.name == "complete_run":
                    return self.finish(completed=True)
            tripped = _advance_gate_streak(self.gate_streak, turn_hits)
            if tripped is not None:
                name, failure_class = tripped
                failure = RepeatedGateLoop(
                    f"{name} hit {failure_class} on 3 consecutive model turns."
                )
                add_step(
                    self.trace, kind="gate", name=name, result=str(failure),
                    failure_class=failure.failure_class,
                )
                return self.finish(completed=False, failure=failure)
            self.checkpoint()
        return self.trace


def run_scripted(script_name, *, checkpoint_path=None, resume=False, stop_after=None, step_budget=PUBLISHED_STEP_CAP, cost_budget=1.0, calls=None):
    """Run a named fixture on the scripted model. Never constructs the Foundry client."""
    sequence = list(calls if calls is not None else SCRIPTS[script_name])
    case_id = SCRIPT_CASE.get(script_name, "ESC-1042")
    start = 0
    model = ScriptedModel(sequence, start=start)
    loop = AgentLoop(
        model, case_id=case_id, script_name=script_name,
        checkpoint_path=checkpoint_path, step_budget=step_budget, cost_budget=cost_budget,
    )
    if resume:
        try:
            loop.resume()
        except AgentFailure as exc:
            add_step(loop.trace, kind="gate", name="resume", result=str(exc), failure_class=exc.failure_class)
            loop.trace["outcome"] = build_outcome(loop.executor, completed=False, failure=exc)
            return loop.trace
    return loop.run(stop_after=stop_after)


def _advance_gate_streak(streak, turn_hits):
    """Count one hit per tool and gate per model turn. Return the pair that reached 3."""
    tripped = None
    for key in list(streak):
        if key not in turn_hits:
            streak[key] = 0
    for key in turn_hits:
        streak[key] = streak.get(key, 0) + 1
        if streak[key] >= 3 and tripped is None:
            tripped = key
    return tripped


def _tool_decision(decision, tool):
    if not decision:
        return None
    copied = dict(decision)
    copied["tool"] = tool
    return copied


def _add_model_usage(trace, routing):
    if not routing:
        return
    bucket = trace["totals"].setdefault("by_model", {})
    for tier in ("small", "large"):
        row = (routing.get("models") or {}).get(tier)
        if not row:
            continue
        slot = bucket.setdefault(row["model_id"], {
            "tier": tier, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0,
        })
        slot["prompt_tokens"] += row["prompt_tokens"]
        slot["completion_tokens"] += row["completion_tokens"]
        slot["cost_usd"] = round(slot["cost_usd"] + row["cost_usd"], 6)


def write_trace(trace, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps_trace(trace) + "\n", encoding="utf-8")
    return path
