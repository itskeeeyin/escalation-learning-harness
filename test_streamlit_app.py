"""Smoke test for the Streamlit demo loaders. No network."""

import json
import tempfile
import unittest
from pathlib import Path

import streamlit_app


class StreamlitDemoTests(unittest.TestCase):
    def test_import_and_case_walk(self):
        frames = streamlit_app.case_walk()
        self.assertGreater(len(frames), 1)
        self.assertEqual(frames[0]["view"]["case_id"], "ESC-1042")
        self.assertIsNone(frames[-1]["error"])
        self.assertEqual(frames[-1]["view"]["stage"], "Closed")

    def test_scripted_and_live_traces(self):
        scripted = streamlit_app.scripted_trace()
        self.assertEqual(scripted["case_id"], "ESC-1042")
        self.assertTrue(scripted["steps"])
        names = streamlit_app.live_trace_names()
        self.assertIn("esc-1042-foundry.json", names)
        self.assertEqual(names[0], "esc-1042-foundry.json")
        self.assertGreater(len(names), 1)
        live = streamlit_app.load_live_trace("esc-1042-foundry.json")
        self.assertTrue(live.get("live"))
        rows = streamlit_app.trace_rows(live)
        self.assertEqual(len(rows), len(live["steps"]))
        self.assertTrue(rows)
        summary = streamlit_app.trace_summary(live)
        self.assertIn("completed", summary)
        self.assertIn("cost_usd", summary)
        self.assertEqual(bool(summary["completed"]), not bool(summary["stop_reason"]))
        if summary["completed"]:
            self.assertEqual(streamlit_app.stop_reason_text(summary), "none (run completed)")
        self.assertEqual(streamlit_app.run_label("esc-1042-foundry.json"), "Recorded run on Crusoe Foundry")
        earlier = streamlit_app.load_live_trace("esc-1042-foundry-run3.json")
        earlier_summary = streamlit_app.trace_summary(earlier)
        self.assertEqual(earlier_summary["stop_reason"], "WrongCaseType")
        self.assertFalse(earlier_summary["completed"])
        earlier_rows = streamlit_app.trace_rows(earlier)
        self.assertTrue(any(row.get("routing_decision") for row in earlier_rows))

    def test_missing_and_malformed_traces(self):
        with self.assertRaises(streamlit_app.TraceFileMissing) as missing:
            streamlit_app.load_trace_file(Path("/tmp/does-not-exist-esc-1042.json"))
        self.assertEqual(type(missing.exception).__name__, "TraceFileMissing")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(streamlit_app.TraceMalformed):
                streamlit_app.load_trace_file(path)
            path.write_text(json.dumps(["not", "a", "trace"]), encoding="utf-8")
            with self.assertRaises(streamlit_app.TraceMalformed):
                streamlit_app.load_trace_file(path)


if __name__ == "__main__":
    unittest.main()
