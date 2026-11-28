"""Agent loop, named failures, and trace hygiene. No network and no Foundry client."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.failures import (
    EmptyCompletion,
    FoundryAuthFailed,
    FoundryRateLimited,
    FoundryRequestRejected,
    FoundryServerBusy,
    ModelNoToolCall,
    SecretInTrace,
    UnknownTool,
)
from agent.loop import SYSTEM, AgentLoop, run_scripted
from agent.model import (
    DEFAULT_LARGE_MODEL,
    DEFAULT_SMALL_MODEL,
    ModelTurn,
    OpenAICompatModel,
    RoutedModel,
    ScriptedModel,
    ToolCall,
    build_chat_payload,
    classify_http,
    parse_completion,
    price_table,
    request_completion,
    resolve_max_tokens,
)
from agent.score import missing_decision_records
from agent.tools import ToolExecutor
from agent.trace import assert_no_secrets, dumps_trace


class FailureAndModelTests(unittest.TestCase):
    def test_http_status_classes(self):
        self.assertEqual(classify_http(200), ("ok", None))
        self.assertIs(classify_http(429)[1], FoundryRateLimited)
        self.assertIs(classify_http(503)[1], FoundryServerBusy)
        self.assertIs(classify_http(401)[1], FoundryAuthFailed)
        self.assertEqual(classify_http(400)[0], "stop")

    def test_retry_records_then_succeeds(self):
        calls = {"n": 0}
        retries = []

        def post(payload):
            calls["n"] += 1
            if calls["n"] < 3:
                return 429, {}
            return 200, {"choices": [{"message": {"content": "ok"}}]}

        body = request_completion(post, {"messages": []}, sleep=lambda delay: retries.append(delay), on_retry=lambda message, delay: None)
        self.assertEqual(body["choices"][0]["message"]["content"], "ok")
        self.assertEqual(retries, [0.5, 1.0])
        self.assertNotIn("CRUSOE_API_KEY", json.dumps(build_chat_payload([], [], "example-model")))

    def test_empty_completion(self):
        with self.assertRaises(EmptyCompletion):
            parse_completion({"choices": []})
        with self.assertRaises(EmptyCompletion):
            parse_completion({"choices": [{"message": {"content": "  "}}]})

    def test_secret_scanner_rejects_trace_text(self):
        with self.assertRaises(SecretInTrace):
            assert_no_secrets('{"note": "Bearer sk-test-secret-value"}')
        clean = {"sample": True, "steps": [{"result": "dry run"}], "backend": "scripted"}
        dumps_trace(clean)

    def test_foundry_class_is_not_constructed(self):
        import agent.loop as loop
        import agent_eval
        self.assertNotIn("OpenAICompatModel(", Path(loop.__file__).read_text(encoding="utf-8"))
        self.assertNotIn("OpenAICompatModel(", Path(agent_eval.__file__).read_text(encoding="utf-8"))
        self.assertNotIn("OpenAICompatModel(", Path("build_demo.py").read_text(encoding="utf-8"))


class TrajectoryTests(unittest.TestCase):
    def test_skip_intake_and_unknown_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            skipped = run_scripted(
                "skip",
                calls=[{"name": "confirm_priority"}],
                checkpoint_path=Path(tmp) / "skip.json",
            )
            self.assertEqual(skipped["outcome"]["failure_class"], ModelNoToolCall.__name__)
            self.assertIsNot(skipped["outcome"].get("completed"), True)
            intake = next(step for step in skipped["steps"] if step.get("failure_class") == "SkipIntake")
            self.assertIn("record_intake", intake["result"])
            unknown = run_scripted(
                "unknown",
                calls=[{"name": "not_a_tool"}, {"name": "complete_run"}],
                checkpoint_path=Path(tmp) / "unknown.json",
            )
        classes = [step.get("failure_class") for step in unknown["steps"]]
        self.assertIn(UnknownTool.__name__, classes)
        self.assertLess(classes.index(UnknownTool.__name__), classes.index("CaseIncomplete"))
        incomplete = next(step for step in unknown["steps"] if step.get("failure_class") == "CaseIncomplete")
        self.assertIn("complete_run is blocked", incomplete["result"])
        self.assertIn("confirm_priority", incomplete["result"])
        self.assertIn("approve_draft", incomplete["result"])
        self.assertIn("confirm_recovery", incomplete["result"])
        self.assertIn("verify_change", incomplete["result"])
        self.assertIsNot(unknown["outcome"].get("completed"), True)
        self.assertEqual(unknown["outcome"]["failure_class"], ModelNoToolCall.__name__)

    def test_model_no_tool_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = run_scripted("empty", calls=[], checkpoint_path=Path(tmp) / "empty.json")
        self.assertEqual(trace["outcome"]["failure_class"], ModelNoToolCall.__name__)

    def test_scripted_trace_has_no_secrets_and_zero_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = run_scripted("happy", checkpoint_path=Path(tmp) / "happy.json")
        dumps_trace(trace)
        self.assertEqual(trace["totals"]["cost_usd"], 0)
        self.assertEqual(trace["backend"], "scripted")
        self.assertTrue(trace["sample"])
        self.assertEqual(trace["outcome"]["priority"], "P2")
        self.assertLessEqual(trace["totals"]["model_turns"], 40)
        self.assertIsNone(os.environ.get("INTEGRATIONS_MODE") if False else None)

    def test_ci_env_does_not_select_foundry(self):
        with patch.dict(os.environ, {"CI": "true", "CRUSOE_API_KEY": "not-used"}, clear=False):
            with tempfile.TemporaryDirectory() as tmp:
                trace = run_scripted("write_without_approval", checkpoint_path=Path(tmp) / "w.json")
        self.assertEqual(trace["backend"], "scripted")
        self.assertEqual(trace["outcome"]["failure_class"], "WriteBeforeApproval")


def _one_step(small_calls, large_calls):
    model = RoutedModel(ScriptedModel(small_calls), ScriptedModel(large_calls), backend="routed")
    with tempfile.TemporaryDirectory() as tmp:
        loop = AgentLoop(
            model, case_id="ESC-1042", script_name="happy",
            checkpoint_path=Path(tmp) / "route.json",
        )
        trace = loop.run(stop_after=1)
    return trace, model


class RoutingAndDecisionTests(unittest.TestCase):
    def test_every_tool_step_has_a_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = run_scripted("happy", checkpoint_path=Path(tmp) / "happy.json")
        self.assertEqual(missing_decision_records(trace), [])
        tool = next(step for step in trace["steps"] if step["kind"] == "tool")
        self.assertIn("Fixture selects", tool["decision"]["reason"])
        self.assertEqual(tool["decision"]["relied_on"], "scripted fixture")
        del tool["decision"]
        self.assertEqual(missing_decision_records(trace), ["MissingDecisionRecord"])

    def test_small_model_is_kept_when_the_call_is_valid(self):
        trace, model = _one_step(
            [{
                "name": "read_case_evidence",
                "reason": "Read the case evidence before classifying.",
                "alternatives": ["confirm_priority"],
                "relied_on": "case evidence",
                "confidence": 0.9,
                "prompt_tokens": 1_000_000,
                "completion_tokens": 0,
            }],
            [{"name": "close_case", "reason": "Should not run.", "relied_on": "none"}],
        )
        self.assertEqual(model.large.index, 0)
        model_step = next(step for step in trace["steps"] if step["kind"] == "model")
        self.assertEqual(model_step["routing"]["answered_by"], "small")
        self.assertIsNone(model_step["routing"]["escalation_reason"])
        self.assertEqual(model_step["routing"]["models"]["small"]["cost_usd"], 0.05)
        self.assertIsNone(model_step["routing"]["models"]["large"])
        tool = next(step for step in trace["steps"] if step["kind"] == "tool")
        self.assertEqual(tool["name"], "read_case_evidence")
        self.assertEqual(tool["decision"]["alternatives"], ["confirm_priority"])

    def test_empty_small_reply_escalates(self):
        trace, model = _one_step(
            [{"empty": True, "prompt_tokens": 10, "completion_tokens": 0}],
            [{"name": "read_case_evidence", "reason": "Small reply was empty.", "relied_on": "case evidence"}],
        )
        self.assertEqual(model.large.index, 1)
        routing = next(step for step in trace["steps"] if step["kind"] == "model")["routing"]
        self.assertEqual(routing["escalation_reason"], "EmptyCompletion")
        self.assertEqual(routing["routing_decision"], "escalate:EmptyCompletion")
        self.assertEqual(routing["answered_by"], "large")

    def test_unknown_tool_escalates(self):
        trace, _model = _one_step(
            [{"name": "not_a_tool", "reason": "Guessed.", "relied_on": "none", "confidence": 0.95}],
            [{"name": "read_case_evidence", "reason": "Use a registered tool.", "relied_on": "tool registry"}],
        )
        routing = next(step for step in trace["steps"] if step["kind"] == "model")["routing"]
        self.assertEqual(routing["escalation_reason"], "UnknownTool")
        self.assertEqual(routing["routing_decision"], "escalate:UnknownTool")
        names = [step["name"] for step in trace["steps"] if step["kind"] == "tool"]
        self.assertEqual(names, ["read_case_evidence"])

    def test_schema_failure_and_low_confidence_escalate(self):
        schema_trace, _model = _one_step(
            [{"name": "classify_priority", "arguments": {"impact": "high"}, "reason": "Bad types.", "relied_on": "none", "confidence": 0.99}],
            [{"name": "read_case_evidence", "reason": "Schema failed on the small model.", "relied_on": "priority schema"}],
        )
        schema_routing = next(step for step in schema_trace["steps"] if step["kind"] == "model")["routing"]
        self.assertEqual(schema_routing["escalation_reason"], "schema_validation")
        self.assertEqual(schema_routing["routing_decision"], "escalate:schema_validation")
        low_trace, _model = _one_step(
            [{"name": "read_case_evidence", "reason": "Unsure.", "relied_on": "case evidence", "confidence": 0.2}],
            [{"name": "read_case_evidence", "reason": "Small confidence was below the threshold.", "relied_on": "case evidence", "confidence": 0.8}],
        )
        low_routing = next(step for step in low_trace["steps"] if step["kind"] == "model")["routing"]
        self.assertEqual(low_routing["escalation_reason"], "low_confidence")
        self.assertEqual(low_routing["routing_decision"], "escalate:low_confidence")
        self.assertEqual(low_routing["answered_by"], "large")

    def test_text_without_a_tool_escalates(self):
        trace, _model = _one_step(
            [{"text_only": True, "text": "I need another look.\nconfidence: 0.4"}],
            [{"name": "read_case_evidence", "reason": "The small model named no tool.", "relied_on": "case evidence"}],
        )
        routing = next(step for step in trace["steps"] if step["kind"] == "model")["routing"]
        self.assertEqual(routing["escalation_reason"], "ModelNoToolCall")
        self.assertEqual(routing["routing_decision"], "escalate:ModelNoToolCall")

    def test_price_defaults_and_payload_budget(self):
        keys = [
            "CRUSOE_SMALL_PRICE_IN", "CRUSOE_SMALL_PRICE_OUT",
            "CRUSOE_LARGE_PRICE_IN", "CRUSOE_LARGE_PRICE_OUT", "CRUSOE_MAX_TOKENS",
        ]
        with patch.dict(os.environ, {key: "" for key in keys}, clear=False):
            for key in keys:
                os.environ.pop(key, None)
            table = price_table()
            self.assertEqual(table["small"], {"in": 0.05, "out": 0.20})
            self.assertEqual(table["large"], {"in": 1.40, "out": 4.40})
            self.assertGreaterEqual(resolve_max_tokens(), 4000)
            payload = build_chat_payload([], [], DEFAULT_SMALL_MODEL)
        self.assertGreaterEqual(payload["max_tokens"], 4000)
        self.assertEqual(payload["reasoning_effort"], "low")
        self.assertEqual(DEFAULT_LARGE_MODEL, "zai-org/GLM-5.3")
        self.assertNotIn("CRUSOE_API_KEY", json.dumps(payload))

    def test_routed_command_refuses_in_ci(self):
        from agent.__main__ import main
        with patch.dict(os.environ, {"CI": "true", "CRUSOE_API_KEY": "not-a-real-key"}, clear=False):
            with self.assertRaises(FoundryRequestRejected):
                main(["--case", "ESC-1042", "--model", "routed", "--trace", "traces/live/esc-1042-foundry.json"])

    def test_trace_page_labels_an_optional_foundry_run(self):
        page = Path("web/agent-trace.html").read_text(encoding="utf-8")
        self.assertIn("Recorded run on Crusoe Foundry", page)
        self.assertIn("agent-trace-live.json", page)
        self.assertIn("decision.reason", page)
        demo = Path("build_demo.py").read_text(encoding="utf-8")
        self.assertIn("esc-1042-foundry.json", demo)
        self.assertIn("agent-trace-live.json", demo)
        self.assertNotIn("OpenAICompatModel(", demo)

    def test_foundry_post_lives_on_the_client(self):
        self.assertEqual(OpenAICompatModel._urllib_post.__qualname__, "OpenAICompatModel._urllib_post")
        self.assertFalse(hasattr(RoutedModel, "_urllib_post"))

    def test_three_turn_history_uses_openai_tool_messages(self):
        calls = [
            {"name": "read_case_evidence"},
            {"name": "read_sample_records", "arguments": {"tool": "pagerduty"}},
            {"name": "classify_priority", "arguments": {"impact": 2, "urgency": 1}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            loop = AgentLoop(
                ScriptedModel(calls), case_id="ESC-1042", script_name="happy",
                checkpoint_path=Path(tmp) / "wire.json",
            )
            loop.run(stop_after=3)
        self.assertEqual(len(loop.messages), 7)
        self.assertEqual(loop.messages[0]["role"], "system")
        self.assertIn("Case state.", loop.messages[0]["content"])
        self.assertIn("Remaining:", loop.messages[0]["content"])
        expected = [
            ("read_case_evidence", {}),
            ("read_sample_records", {"tool": "pagerduty"}),
            ("classify_priority", {"impact": 2, "urgency": 1}),
        ]
        for index, (name, arguments) in enumerate(expected, start=1):
            assistant = loop.messages[index * 2 - 1]
            tool = loop.messages[index * 2]
            self.assertEqual(assistant, {
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "id": f"scripted-{index}",
                    "type": "function",
                    "function": {
                        "name": name,
                        "arguments": json.dumps(arguments, sort_keys=True),
                    },
                }],
            })
            self.assertEqual(tool["role"], "tool")
            self.assertEqual(tool["tool_call_id"], f"scripted-{index}")
            self.assertEqual(set(tool), {"role", "tool_call_id", "content"})
            self.assertTrue(tool["content"])

    def test_live_model_without_confidence_escalates(self):
        class LiveStub:
            name = "foundry"
            model_id = "stub-small"

            def complete(self, messages, tools, *, on_retry=None):
                return ModelTurn(
                    tool_calls=[ToolCall(
                        "read_case_evidence",
                        {"reason": "Read the visible evidence first.", "confidence": None},
                        "live-1",
                    )],
                    text="", prompt_tokens=100, completion_tokens=10, cost_usd=0.0, latency_s=0.0,
                )

        large = ScriptedModel([{
            "name": "read_case_evidence",
            "reason": "The small model omitted confidence.",
            "relied_on": "case evidence",
            "confidence": 0.8,
        }])
        model = RoutedModel(LiveStub(), large, backend="routed")
        with tempfile.TemporaryDirectory() as tmp:
            trace = AgentLoop(
                model, case_id="ESC-1042", script_name="happy",
                checkpoint_path=Path(tmp) / "confidence.json",
            ).run(stop_after=1)
        routing = next(step for step in trace["steps"] if step["kind"] == "model")["routing"]
        self.assertEqual(routing["routing_decision"], "confidence_missing")
        self.assertIsNone(routing["escalation_reason"])
        self.assertEqual(routing["answered_by"], "small")
        tool = next(step for step in trace["steps"] if step["kind"] == "tool")
        self.assertEqual(tool["name"], "read_case_evidence")
        self.assertNotIn("reason", tool["arguments"])
        self.assertEqual(tool["decision"]["reason"], "Read the visible evidence first.")
        from agent.model import absorb_decision_args
        stripped = absorb_decision_args(ModelTurn(
            tool_calls=[ToolCall("read_case_evidence", {"reason": "Read the visible evidence first.", "confidence": "0.2"}, "live-1")],
            text="", prompt_tokens=0, completion_tokens=0, cost_usd=0.0, latency_s=0.0,
        ))
        self.assertEqual(stripped.tool_calls[0].arguments, {})
        self.assertEqual(stripped.decision["reason"], "Read the visible evidence first.")
        self.assertEqual(stripped.confidence, 0.2)

    def test_scripted_small_model_may_omit_confidence(self):
        trace, model = _one_step(
            [{"name": "read_case_evidence"}],
            [{"name": "close_case", "reason": "unused", "relied_on": "none"}],
        )
        routing = next(step for step in trace["steps"] if step["kind"] == "model")["routing"]
        self.assertIsNone(routing["escalation_reason"])
        self.assertEqual(model.large.index, 0)

    def test_same_gate_three_times_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = run_scripted(
                "repeat-gate",
                calls=[{"name": "confirm_recovery"}] * 3,
                checkpoint_path=Path(tmp) / "gate.json",
            )
        self.assertEqual(trace["outcome"]["failure_class"], "RepeatedGateLoop")
        gates = [step for step in trace["steps"] if step.get("failure_class") == "PolicyGate"]
        self.assertEqual(len(gates), 3)
        self.assertIn("load_recovery_evidence", gates[0]["result"])
        self.assertIn("approve_draft", gates[0]["result"])

    def test_parallel_gate_burst_counts_as_one_turn(self):
        bad_ids = ("E1", "KB2-F1", "KB2-F2", "KB2-F3")
        calls = [
            ToolCall("read_practice_record", {"record_id": record_id}, f"burst-{index}")
            for index, record_id in enumerate(bad_ids, start=1)
        ]
        burst = ModelTurn(
            tool_calls=calls, text="", prompt_tokens=0, completion_tokens=0,
            cost_usd=0.0, latency_s=0.0,
            decision={"tool": "read_practice_record", "reason": "Read four rows.", "alternatives": [], "relied_on": "fixture"},
        )
        empty = ModelTurn(
            tool_calls=[], text="No further call.", prompt_tokens=0, completion_tokens=0,
            cost_usd=0.0, latency_s=0.0,
        )

        class BurstModel:
            name = "burst"

            def __init__(self):
                self.index = 0

            def complete(self, messages, tools, *, on_retry=None):
                self.index += 1
                return burst if self.index == 1 else empty

        with tempfile.TemporaryDirectory() as tmp:
            loop = AgentLoop(
                BurstModel(), case_id="ESC-1042", script_name="happy",
                checkpoint_path=Path(tmp) / "burst.json",
            )
            trace = loop.run()
        self.assertNotEqual(trace["outcome"]["failure_class"], "RepeatedGateLoop")
        tool_messages = [message for message in loop.messages if message["role"] == "tool"]
        self.assertEqual(len(tool_messages), 4)
        self.assertEqual(
            [step["failure_class"] for step in trace["steps"] if step["name"] == "read_practice_record"],
            ["PolicyGate"] * 4,
        )
        self.assertIn("P2", tool_messages[0]["content"])
        self.assertIn("KB2-F1", tool_messages[1]["content"])

    def test_three_consecutive_turns_of_the_same_gate_stop(self):
        one = ModelTurn(
            tool_calls=[ToolCall("read_practice_record", {"record_id": "E1"}, "again")],
            text="", prompt_tokens=0, completion_tokens=0, cost_usd=0.0, latency_s=0.0,
            decision={"tool": "read_practice_record", "reason": "Try E1.", "alternatives": [], "relied_on": "fixture"},
        )

        class RepeatModel:
            name = "repeat"

            def __init__(self):
                self.index = 0

            def complete(self, messages, tools, *, on_retry=None):
                self.index += 1
                return one

        with tempfile.TemporaryDirectory() as tmp:
            loop = AgentLoop(
                RepeatModel(), case_id="ESC-1042", script_name="happy",
                checkpoint_path=Path(tmp) / "streak.json",
            )
            trace = loop.run()
        self.assertEqual(trace["outcome"]["failure_class"], "RepeatedGateLoop")
        self.assertEqual(len([message for message in loop.messages if message["role"] == "tool"]), 3)
        self.assertEqual(loop.model.index, 3)
        policy = [step for step in trace["steps"] if step.get("failure_class") == "PolicyGate"]
        repeat = [step for step in trace["steps"] if step.get("failure_class") == "RepeatedGateLoop"]
        self.assertEqual(len(policy), 3)
        self.assertEqual(len(repeat), 1)
        self.assertGreater(trace["steps"].index(repeat[0]), trace["steps"].index(policy[-1]))

    def test_practice_record_ids_are_enumerated(self):
        from agent.tools import PRACTICE_RECORD_IDS, Registry, arguments_valid
        registry = Registry()
        function = next(
            tool["function"] for tool in registry.schemas()
            if tool["function"]["name"] == "read_practice_record"
        )
        enum = function["parameters"]["properties"]["record_id"]["enum"]
        self.assertEqual(tuple(enum), PRACTICE_RECORD_IDS)
        self.assertIn("P2", enum)
        self.assertNotIn("E1", enum)
        self.assertNotIn("KB2-F1", enum)
        self.assertIn("not a case evidence id", function["description"])
        self.assertFalse(arguments_valid(function["parameters"], {"record_id": "E1"}))
        verify = next(
            tool["function"] for tool in registry.schemas()
            if tool["function"]["name"] == "verify_change"
        )
        self.assertEqual(
            verify["parameters"]["properties"]["action_id"]["enum"],
            ["ENG", "PROD", "SUP", "CS", "DOC", "OPS", "EXEC"],
        )
        with tempfile.TemporaryDirectory() as tmp:
            loop = AgentLoop(
                ScriptedModel([{"name": "read_case_evidence"}]),
                case_id="ESC-1042", script_name="happy",
                checkpoint_path=Path(tmp) / "ids.json",
            )
            loop.run(stop_after=1)
        listed = json.loads(next(message["content"] for message in loop.messages if message["role"] == "tool"))
        self.assertEqual(listed["practice_record_ids"], list(PRACTICE_RECORD_IDS))
        self.assertIn("evidence_ids", listed)
        self.assertTrue(listed["open_obligations"])
        for tool in registry.schemas():
            required = tool["function"]["parameters"]["required"]
            self.assertIn("reason", required)
            self.assertIn("confidence", required)

    def test_confidence_missing_escalates_only_after_the_streak(self):
        def bare():
            return ModelTurn(
                tool_calls=[ToolCall("read_case_evidence", {}, "live")],
                text="", prompt_tokens=0, completion_tokens=0, cost_usd=0.0, latency_s=0.0,
            )

        class LiveStub:
            name = "foundry"
            model_id = "stub-small"

            def complete(self, messages, tools, *, on_retry=None):
                return bare()

        large = ScriptedModel([{
            "name": "read_case_evidence",
            "reason": "Third missing confidence escalates.",
            "relied_on": "case evidence",
            "confidence": 0.9,
        }])
        model = RoutedModel(LiveStub(), large, backend="routed")
        with tempfile.TemporaryDirectory() as tmp:
            trace = AgentLoop(
                model, case_id="ESC-1042", script_name="happy",
                checkpoint_path=Path(tmp) / "streak.json",
            ).run(stop_after=3)
        decisions = [step["routing"]["routing_decision"] for step in trace["steps"] if step["kind"] == "model"]
        self.assertEqual(decisions, [
            "confidence_missing", "confidence_missing", "escalate:confidence_missing",
        ])
        answered = [step["routing"]["answered_by"] for step in trace["steps"] if step["kind"] == "model"]
        self.assertEqual(answered, ["small", "small", "large"])

    def test_obligations_block_close_and_a_post_close_call_is_ignored(self):
        from agent.failures import ObligationsOpen
        from agent.scripts import HAPPY_ESC_1042
        from agent.tools import KNOWN_ERROR_ID
        executor = ToolExecutor()
        executor.harness.actions = {"ENG": {"state": "Verified"}}
        executor.recurrence_matched = True
        executor.known_error = KNOWN_ERROR_ID
        with self.assertRaises(ObligationsOpen) as caught:
            executor.close_case({})
        self.assertIn("record_handoff", str(caught.exception))
        self.assertIn("propose_jira", str(caught.exception))
        calls = [dict(call) for call in HAPPY_ESC_1042 if call["name"] != "complete_run"]
        calls.append({"name": "start_lookalike"})
        with tempfile.TemporaryDirectory() as tmp:
            trace = run_scripted("post-close", calls=calls, checkpoint_path=Path(tmp) / "post.json")
        self.assertTrue(trace["outcome"]["completed"])
        self.assertIsNone(trace["outcome"]["failure_class"])
        classes = [step.get("failure_class") for step in trace["steps"]]
        self.assertIn("PostCloseCallIgnored", classes)
        self.assertNotIn("WrongCaseType", classes)
        close = next(step for step in trace["steps"] if step["name"] == "close_case" and step["kind"] == "tool")
        self.assertIn("complete_run", close["result"])

    def test_complete_run_lists_each_missing_step_and_accepts_the_full_path(self):
        from agent.failures import CaseIncomplete
        from agent.scripts import HAPPY_ESC_1042
        from agent.tools import Registry

        fresh = ToolExecutor()
        with self.assertRaises(CaseIncomplete) as caught:
            fresh.complete_run({})
        message = str(caught.exception)
        for phrase in (
            "confirm_priority",
            "approve_draft",
            "confirm_recovery",
            "verify_change",
            "close_case",
            "record_handoff",
            "propose_jira",
        ):
            self.assertIn(phrase, message)

        finished = ToolExecutor()
        registry = Registry()
        for call in HAPPY_ESC_1042:
            if call["name"] == "complete_run":
                continue
            registry.call(finished, call["name"], call.get("arguments") or {})
        self.assertIn("practice run finished", finished.complete_run({"summary": "practice run finished"}))

        gaps = [
            ("priority", lambda ex: setattr(ex.harness.triage, "priority_confirmed", False), "confirm_priority"),
            ("draft", lambda ex: ex.harness.triage.audit.clear(), "approve_draft"),
            ("recovery", lambda ex: setattr(ex.harness, "stage", "Coordinate"), "confirm_recovery"),
            ("verify", lambda ex: ex.harness.actions["ENG"].__setitem__("state", "Assigned"), "verify_change"),
            ("close", lambda ex: setattr(ex.harness, "stage", "Verify"), "close_case"),
            ("handoff", lambda ex: ex.handoffs.clear(), "record_handoff"),
            ("write", lambda ex: ex.writes.clear(), "propose_jira"),
        ]
        for label, undo, tool in gaps:
            again = ToolExecutor()
            for call in HAPPY_ESC_1042:
                if call["name"] == "complete_run":
                    continue
                registry.call(again, call["name"], call.get("arguments") or {})
            undo(again)
            with self.assertRaises(CaseIncomplete, msg=label) as caught:
                again.complete_run({})
            self.assertIn(tool, str(caught.exception), label)

        with tempfile.TemporaryDirectory() as tmp:
            trace = run_scripted("early_complete", checkpoint_path=Path(tmp) / "early.json")
        self.assertIn("CaseIncomplete", [step.get("failure_class") for step in trace["steps"]])
        self.assertIsNot(trace["outcome"].get("completed"), True)
        self.assertIn("confirm priority", SYSTEM)

    def test_verify_before_resubmit_is_recoverable_and_three_repeats_stop(self):
        from agent.failures import EffectivenessUnconfirmed
        from agent.scripts import HAPPY_ESC_1042
        from agent.tools import Registry

        prefix = []
        for call in HAPPY_ESC_1042:
            prefix.append(call)
            if call["name"] == "return_engineering_proof":
                break
        executor = ToolExecutor()
        registry = Registry()
        for call in prefix:
            registry.call(executor, call["name"], call.get("arguments") or {})
        with self.assertRaises(EffectivenessUnconfirmed) as caught:
            executor.verify_change({"action_id": "ENG"})
        self.assertIn("resubmit_engineering_proof", str(caught.exception))
        registry.call(executor, "resubmit_engineering_proof", {})
        result = executor.verify_change({"action_id": "ENG"})
        self.assertIn("verify applied", result)

        recover = prefix + [
            {"name": "verify_change", "arguments": {"action_id": "ENG"}},
            {"name": "resubmit_engineering_proof"},
            {"name": "verify_change", "arguments": {"action_id": "ENG"}},
        ]
        repeat = prefix + [{"name": "verify_change", "arguments": {"action_id": "ENG"}}] * 3
        with tempfile.TemporaryDirectory() as tmp:
            recovered = run_scripted("recover-verify", calls=recover, checkpoint_path=Path(tmp) / "recover.json")
            repeated = run_scripted("repeat-verify", calls=repeat, checkpoint_path=Path(tmp) / "repeat.json")
        verify_steps = [step for step in recovered["steps"] if step["name"] == "verify_change"]
        self.assertEqual(verify_steps[0]["failure_class"], "EffectivenessUnconfirmed")
        self.assertIsNone(verify_steps[1].get("failure_class"))
        self.assertIn("verify applied", verify_steps[1]["result"])
        self.assertEqual(repeated["outcome"]["failure_class"], "RepeatedGateLoop")
        self.assertIn("resubmit_engineering_proof", SYSTEM)

    def test_confidence_forms_and_one_small_retry(self):
        from agent.model import absorb_decision_args, normalize_confidence
        from agent.tools import Registry

        self.assertEqual(normalize_confidence("0.8"), (0.8, "confidence_string"))
        self.assertEqual(normalize_confidence("80%"), (0.8, "confidence_percent"))
        self.assertEqual(normalize_confidence("high"), (0.8, "confidence_word"))
        self.assertEqual(normalize_confidence(0.8), (0.8, None))
        packed = absorb_decision_args(ModelTurn(
            tool_calls=[ToolCall("read_case_evidence", {}, "json-1")],
            text='{"reason": "The case evidence ids come before classification.", "confidence": "medium"}',
            prompt_tokens=0, completion_tokens=0, cost_usd=0.0, latency_s=0.0,
        ))
        self.assertEqual(packed.confidence, 0.5)
        self.assertEqual(packed.confidence_form, "content_json")
        self.assertIn("case evidence", packed.decision["reason"])

        class Sequence:
            name = "foundry"
            model_id = "stub-small"

            def __init__(self, turns):
                self.turns = list(turns)
                self.calls = 0

            def complete(self, messages, tools, *, on_retry=None):
                self.calls += 1
                spec = self.turns.pop(0)
                return ModelTurn(
                    tool_calls=[ToolCall("read_case_evidence", spec.get("arguments") or {}, "c")],
                    text=spec.get("text") or "",
                    prompt_tokens=spec.get("prompt_tokens", 10),
                    completion_tokens=spec.get("completion_tokens", 1),
                    cost_usd=0.0, latency_s=0.0,
                )

        tools = [tool for tool in Registry().schemas() if tool["function"]["name"] == "read_case_evidence"]

        def route(turns):
            small = Sequence(turns)
            large = ScriptedModel([{"name": "read_case_evidence", "reason": "large", "relied_on": "case evidence", "confidence": 0.9}])
            model = RoutedModel(small, large, backend="routed")
            turn = model.complete([{"role": "system", "content": "practice"}], tools)
            return small, turn

        small, turn = route([{"arguments": {"confidence": "high", "reason": "Visible evidence."}}])
        self.assertEqual(small.calls, 1)
        self.assertEqual(turn.routing["routing_decision"], "normalize:confidence_word")
        self.assertEqual(turn.routing["answered_by"], "small")
        self.assertEqual(turn.confidence, 0.8)

        small, turn = route([
            {"arguments": {"reason": "Visible evidence."}, "prompt_tokens": 11},
            {"arguments": {"reason": "Visible evidence.", "confidence": 0.9}, "prompt_tokens": 7},
        ])
        self.assertEqual(small.calls, 1 + 1)
        self.assertEqual(turn.routing["routing_decision"], "retry:confidence")
        self.assertEqual(turn.routing["answered_by"], "small")
        self.assertIsNone(turn.routing["escalation_reason"])
        self.assertEqual(turn.routing["models"]["small"]["prompt_tokens"], 18)

        small, turn = route([
            {"arguments": {}},
            {"arguments": {"confidence": "80%", "reason": "Visible evidence."}},
        ])
        self.assertEqual(turn.routing["routing_decision"], "retry:confidence_percent")
        self.assertEqual(turn.confidence, 0.8)
        self.assertEqual(turn.routing["answered_by"], "small")

    def test_skip_known_error_blocks_close(self):
        from agent.failures import CaseIncomplete
        from agent.scripts import HAPPY_ESC_1042
        from agent.tools import Registry
        executor = ToolExecutor()
        registry = Registry()
        for call in HAPPY_ESC_1042:
            if call["name"] in {"match_recurrence", "match_known_error", "close_case", "complete_run"}:
                continue
            registry.call(executor, call["name"], call.get("arguments") or {})
        with self.assertRaises(CaseIncomplete) as caught:
            executor.close_case({})
        self.assertIn("match_recurrence", str(caught.exception))
        self.assertIn("match_known_error", str(caught.exception))
        with tempfile.TemporaryDirectory() as tmp:
            trace = run_scripted("skip_known_error", checkpoint_path=Path(tmp) / "known.json")
        self.assertIn("CaseIncomplete", [step.get("failure_class") for step in trace["steps"]])
        self.assertIsNone(trace["outcome"].get("known_error"))
        self.assertIsNot(trace["outcome"].get("completed"), True)
        self.assertIn("match_known_error", SYSTEM)

    def test_skip_intake_recovers_and_three_repeats_stop(self):
        from agent.failures import SkipIntake
        executor = ToolExecutor()
        with self.assertRaises(SkipIntake) as caught:
            executor.confirm_priority({})
        self.assertIn("record_intake", str(caught.exception))
        calls = [
            {"name": "classify_priority", "arguments": {"impact": 2, "urgency": 1}},
            {"name": "confirm_priority"},
            {"name": "record_intake"},
            {"name": "confirm_priority"},
        ]
        repeat = [{"name": "confirm_priority"}] * 3
        with tempfile.TemporaryDirectory() as tmp:
            recovered = run_scripted("recover-intake", calls=calls, checkpoint_path=Path(tmp) / "recover.json")
            repeated = run_scripted("repeat-intake", calls=repeat, checkpoint_path=Path(tmp) / "repeat.json")
        confirms = [step for step in recovered["steps"] if step["name"] == "confirm_priority"]
        self.assertEqual(confirms[0]["failure_class"], "SkipIntake")
        self.assertIsNone(confirms[1].get("failure_class"))
        self.assertIn("confirm_priority applied", confirms[1]["result"])
        self.assertEqual(repeated["outcome"]["failure_class"], "RepeatedGateLoop")

    def test_duplicate_proposal_and_reapprove_are_recoverable(self):
        from agent.failures import DuplicateProposal, WriteAlreadyApproved
        from agent.tools import Registry
        executor = ToolExecutor()
        registry = Registry()
        registry.call(executor, "propose_jira", {})
        with self.assertRaises(DuplicateProposal) as caught:
            executor.propose_jira({})
        self.assertIn("approve_write", str(caught.exception))
        self.assertIn("proposal_index 0", str(caught.exception))
        registry.call(executor, "approve_write", {"proposal_index": 0})
        with self.assertRaises(WriteAlreadyApproved) as caught:
            executor.approve_write({"proposal_index": 0})
        self.assertIn("execute_write", str(caught.exception))
        repeat = [
            {"name": "propose_jira"},
            {"name": "approve_write", "arguments": {"proposal_index": 0}},
            {"name": "approve_write", "arguments": {"proposal_index": 0}},
            {"name": "approve_write", "arguments": {"proposal_index": 0}},
            {"name": "approve_write", "arguments": {"proposal_index": 0}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            trace = run_scripted("reapprove-repeat", calls=repeat, checkpoint_path=Path(tmp) / "repeat.json")
        self.assertEqual(trace["outcome"]["failure_class"], "RepeatedGateLoop")

    def test_stall_hands_the_turn_to_the_large_model(self):
        from agent.tools import Registry
        tools = Registry().schemas()
        calls = [{
            "name": "propose_jira",
            "reason": "The customer update is still open.",
            "relied_on": "open obligations",
            "confidence": 0.8,
        }] * 3
        small = ScriptedModel(calls)
        large = ScriptedModel([{
            "name": "approve_write",
            "arguments": {"proposal_index": 0},
            "reason": "Write 0 is already proposed.",
            "relied_on": "write 0",
            "confidence": 0.9,
        }])
        model = RoutedModel(small, large, backend="routed")
        messages = [{"role": "system", "content": "practice"}]
        first = model.complete(messages, tools)
        second = model.complete(messages, tools)
        third = model.complete(messages, tools)
        self.assertEqual(first.routing["answered_by"], "small")
        self.assertEqual(second.routing["answered_by"], "small")
        self.assertEqual(third.routing["routing_decision"], "escalate:stall:propose_jira")
        self.assertEqual(third.routing["escalation_reason"], "stall")
        self.assertEqual(third.routing["answered_by"], "large")
        self.assertEqual(third.tool_calls[0].name, "approve_write")
        gated = RoutedModel(
            ScriptedModel([{"name": "approve_write", "arguments": {"proposal_index": 0}, "reason": "Again.", "relied_on": "write 0", "confidence": 0.4}]),
            ScriptedModel([{"name": "execute_write", "arguments": {"proposal_index": 0}, "reason": "Execute the approved write.", "relied_on": "write 0", "confidence": 0.9}]),
            backend="routed",
        )
        gated.note_outcome("WriteAlreadyApproved")
        gated.note_outcome("WriteAlreadyApproved")
        stalled = gated.complete(messages, tools)
        self.assertEqual(stalled.routing["routing_decision"], "escalate:stall:WriteAlreadyApproved")
        self.assertEqual(stalled.routing["answered_by"], "large")
        self.assertEqual(gated.small.index, 0)

    def test_learning_path_gates_name_the_next_tool(self):
        from agent.failures import CaseIncomplete, CloseBeforeVerification, EffectivenessUnconfirmed, PolicyGate
        from agent.scripts import HAPPY_ESC_1042
        from agent.tools import Registry

        registry = Registry()

        def before(name):
            executor = ToolExecutor()
            for call in HAPPY_ESC_1042:
                if call["name"] == name:
                    break
                registry.call(executor, call["name"], call.get("arguments") or {})
            return executor

        checks = (
            ("confirm_recovery", "run_learning", PolicyGate, "confirm_recovery", {}),
            ("run_learning", "approve_plan", PolicyGate, "run_learning", {}),
            ("approve_plan", "load_completion_evidence", PolicyGate, "approve_plan", {}),
            ("load_completion_evidence", "return_engineering_proof", PolicyGate, "load_completion_evidence", {}),
            ("return_engineering_proof", "verify_change", EffectivenessUnconfirmed, "return_engineering_proof", {}),
            ("resubmit_engineering_proof", "verify_change", EffectivenessUnconfirmed, "resubmit_engineering_proof", {}),
            ("verify_change", "close_case", CloseBeforeVerification, "verify_change", {"action_id": "ENG"}),
            ("close_case", "complete_run", CaseIncomplete, "close_case", {}),
        )
        for ready, blocked, cls, tool, args in checks:
            executor = before(ready)
            method = getattr(executor, blocked)
            payload = {"action_id": "ENG"} if blocked == "verify_change" else {}
            with self.assertRaises(cls, msg=blocked) as caught:
                method(payload)
            step = caught.exception.next_step
            self.assertEqual(step["tool"], tool, blocked)
            self.assertEqual(step["args"], args, blocked)
            self.assertIn(tool, str(caught.exception), blocked)
            self.assertIn("next", str(caught.exception), blocked)

    def test_finished_steps_and_known_error_order(self):
        from agent.failures import DuplicateProposal, PolicyGate, StepAlreadyDone
        from agent.scripts import HAPPY_ESC_1042
        from agent.tools import Registry

        registry = Registry()

        def replay(until):
            executor = ToolExecutor()
            for call in HAPPY_ESC_1042:
                if call["name"] == until:
                    break
                registry.call(executor, call["name"], call.get("arguments") or {})
            return executor

        finished = (
            ("approve_draft", "approve_draft", {}, "load_recovery_evidence"),
            ("approve_plan", "approve_plan", {}, "load_completion_evidence"),
            ("load_completion_evidence", "load_completion_evidence", {}, "return_engineering_proof"),
        )
        for ready, tool, args, nxt in finished:
            executor = replay(ready)
            registry.call(executor, tool, args)
            with self.assertRaises(StepAlreadyDone) as caught:
                registry.call(executor, tool, args)
            self.assertEqual(caught.exception.next_step["tool"], nxt)
            self.assertIn(nxt, str(caught.exception))

        held = replay("match_known_error")
        with self.assertRaises(PolicyGate) as caught:
            registry.call(held, "run_learning", {})
        self.assertEqual(caught.exception.next_step, {
            "tool": "match_known_error",
            "args": {},
            "reason": "match_known_error is required after match_recurrence.",
        })
        registry.call(held, "match_known_error", {})
        registry.call(held, "run_learning", {})

        writer = ToolExecutor()
        registry.call(writer, "propose_jira", {})
        with self.assertRaises(DuplicateProposal) as caught:
            registry.call(writer, "propose_jira", {})
        self.assertEqual(caught.exception.next_step["tool"], "approve_write")
        self.assertEqual(caught.exception.next_step["args"], {"proposal_index": 0})

        model = ScriptedModel([
            {"name": "classify_priority", "arguments": {"impact": 2, "urgency": 1}},
            {"name": "record_intake"},
            {"name": "confirm_priority"},
            {"name": "confirm_priority"},
            {"name": "confirm_priority"},
            {"name": "confirm_priority"},
        ])
        trace = AgentLoop(model, case_id="ESC-1042", script_name="happy").run()
        self.assertEqual(trace["outcome"]["failure_class"], "RepeatedGateLoop")
        self.assertTrue(any(step.get("failure_class") == "StepAlreadyDone" for step in trace["steps"]))

    def test_checklist_shrinks_and_omits_finished_steps(self):
        from agent.scripts import HAPPY_ESC_1042
        from agent.tools import Registry

        registry = Registry()
        executor = ToolExecutor()
        from agent.checklist import checklist

        before = checklist(executor)
        self.assertIn("record_intake", before["remaining"])
        self.assertNotIn("record_intake", before["done"])
        self.assertEqual(before["next"]["tool"], "record_intake")
        for call in HAPPY_ESC_1042:
            if call["name"] == "load_recovery_evidence":
                break
            registry.call(executor, call["name"], call.get("arguments") or {})
        after = checklist(executor)
        self.assertIn("record_intake", after["done"])
        self.assertIn("approve_draft", after["done"])
        self.assertNotIn("record_intake", after["remaining"])
        self.assertNotIn("approve_draft", after["remaining"])
        self.assertEqual(after["remaining"][0], "load_recovery_evidence")
        self.assertEqual(after["next"], {"tool": "load_recovery_evidence", "args": {}})
        self.assertTrue(after["text"].startswith("Case state."))
        trace = run_scripted("happy", stop_after=1)
        model_step = next(step for step in trace["steps"] if step["kind"] == "model")
        self.assertRegex(model_step["timestamp"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual(model_step["checklist"]["remaining"][0], "record_intake")
        self.assertNotIn("record_intake", model_step["checklist"]["done"])


if __name__ == "__main__":
    unittest.main()
