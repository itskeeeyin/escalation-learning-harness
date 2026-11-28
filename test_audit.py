"""Audit log renderer. No network."""

import json
import tempfile
import unittest
from pathlib import Path

from agent.audit import audit_rows, audit_summary, load_trace, main, render
from agent.failures import TraceFileMissing, TraceMalformed


class AuditTests(unittest.TestCase):
    def test_renderer_redacts_and_summarizes(self):
        trace = {
            "case_id": "ESC-1042",
            "run_id": "run-10",
            "recorded_on": "2026-11-28",
            "live": True,
            "steps": [
                {
                    "index": 0,
                    "kind": "model",
                    "name": "foundry",
                    "arguments": {
                        "tool_calls": [{
                            "id": "call_should_not_appear",
                            "name": "approve_draft",
                            "arguments": {"note": "Bearer sk-test-secret-value"},
                        }],
                    },
                    "result": None,
                    "failure_class": None,
                    "cost_usd": 0.01,
                    "latency_s": 1.25,
                    "routing": {"answered_by": "small", "routing_decision": "stay"},
                    "decision": {"tool": "approve_draft"},
                },
                {
                    "index": 1,
                    "kind": "tool",
                    "name": "approve_draft",
                    "arguments": {},
                    "result": "approve_draft is already complete.",
                    "failure_class": "StepAlreadyDone",
                    "cost_usd": 0,
                    "next_step": {"tool": "load_recovery_evidence", "args": {}, "reason": "next"},
                },
                {
                    "index": 2,
                    "kind": "gate",
                    "name": "step_budget",
                    "arguments": {},
                    "result": "Stopped at the published step cap of 40 model turns.",
                    "failure_class": "StepBudgetExceeded",
                    "cost_usd": 0,
                },
            ],
            "outcome": {
                "completed": False,
                "failure_class": "StepBudgetExceeded",
                "known_error": None,
                "incident_state": "Verify",
            },
        }
        rows = audit_rows(trace)
        self.assertEqual(rows[0]["actor"], "small model")
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(rows[0]["timestamp"], "not recorded")
        self.assertEqual(rows[0]["duration_s"], 1.25)
        self.assertEqual(rows[0]["call"], "approve_draft(note=[redacted])")
        self.assertNotIn("call_should_not_appear", rows[0]["call"])
        self.assertNotIn("tool_calls", rows[0]["call"])
        self.assertEqual(rows[1]["actor"], "harness")
        self.assertEqual(rows[1]["status"], "recoverable error")
        self.assertEqual(rows[1]["failure_class"], "StepAlreadyDone")
        self.assertIn("load_recovery_evidence", rows[1]["next_step"])
        self.assertEqual(rows[2]["status"], "hard stop")
        summary = audit_summary(trace)
        self.assertEqual(summary["error_counts"]["StepAlreadyDone"], 1)
        self.assertEqual(summary["error_counts"]["StepBudgetExceeded"], 1)
        self.assertIn("record_intake", summary["open_obligations"])
        self.assertNotIn("case stage is Verify", summary["open_obligations"])
        markdown = render(trace, "md")
        self.assertIn("StepAlreadyDone", markdown)
        self.assertIn("## Summary", markdown)
        self.assertIn("not recorded", markdown)
        self.assertNotIn("sk-test", markdown)
        self.assertNotIn("call_should_not_appear", markdown)
        self.assertIn("load_recovery_evidence", render(trace, "csv"))
        jsonl = render(trace, "jsonl")
        self.assertIn("StepBudgetExceeded", jsonl)
        self.assertIn("call_should_not_appear", jsonl)

    def test_missing_and_malformed_files(self):
        with self.assertRaises(TraceFileMissing):
            load_trace(Path("/tmp/does-not-exist-audit.json"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(TraceMalformed):
                load_trace(path)
            path.write_text(json.dumps({"steps": "nope"}), encoding="utf-8")
            self.assertEqual(main([str(path)]), 1)


if __name__ == "__main__":
    unittest.main()
