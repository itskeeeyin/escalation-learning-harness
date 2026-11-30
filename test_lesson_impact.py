import json
import unittest
from datetime import date
from pathlib import Path

from lesson_impact import (
    EXAMPLE, DuplicateImpactPair, ImpactCountInvalid, ImpactMissingField,
    ImpactUnexpectedField, ImpactUnlabeled, MismatchedIssueType,
    QuarterBaselineRejected, RepeatsExceedEscalations, UnequalWindows,
    UnknownIssueType, WindowOutOfOrder, load_impact,
)
from measurement import CONFIG

ROOT = Path(__file__).resolve().parent
BANNED = (
    "interview",
    "hiring manager",
    "recruiter",
    "job search",
    "portfolio",
    "production-ready",
    "production ready",
)


def _payload():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def load_impact_from(payload):
    import tempfile
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "lesson-impact.example.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return load_impact(path)


def _quarter_baseline(area):
    rates = [
        area["quarters"][quarter]["escalations"] / area["quarters"][quarter]["volume"] * 100
        for quarter in CONFIG["baseline_quarters"]
    ]
    return sum(rates) / len(rates)


class LessonImpactTests(unittest.TestCase):
    def test_example_file_loads_labeled_pairs(self):
        loaded = load_impact()
        self.assertTrue(loaded["example"])
        self.assertEqual(loaded["label"], "example data")
        self.assertIn("example", loaded["disclaimer"].lower())
        self.assertEqual(loaded["complements"], "scorecard quarter baseline")
        self.assertFalse(loaded["replaces_quarter_baseline"])
        self.assertNotIn("baseline_quarters", loaded)
        areas = [area["name"] for area in CONFIG["areas"]]
        self.assertEqual([pair.issue_type for pair in loaded["pairs"]], areas)
        for pair in loaded["pairs"]:
            self.assertEqual(pair.as_dict()["label"], "example data")
            self.assertEqual(pair.as_dict()["reached"], "escalation management")
            self.assertEqual(pair.before.window_days, pair.after.window_days)
            self.assertEqual(pair.before.window_days, 90)

    def test_raw_pairs_and_deltas(self):
        by_id = {pair.id: pair for pair in load_impact()["pairs"]}
        first = by_id["EX-IMP-1"]
        self.assertEqual(first.issue_type, "Template authoring")
        self.assertEqual(first.unit, "draft edits")
        self.assertEqual(first.reached_on, "2026-07-01")
        self.assertEqual(first.before.escalations, 12)
        self.assertEqual(first.before.repeats, 5)
        self.assertEqual(first.before.median_resolve_hours, 36)
        self.assertEqual(first.before.volume, 400)
        self.assertEqual(first.before.window_start, "2026-04-02")
        self.assertEqual(first.before.window_end, "2026-06-30")
        self.assertEqual(first.after.escalations, 4)
        self.assertEqual(first.after.repeats, 1)
        self.assertEqual(first.after.median_resolve_hours, 14)
        self.assertEqual(first.after.window_start, "2026-07-01")
        self.assertEqual(first.delta.escalations, -8)
        self.assertEqual(first.delta.repeats, -4)
        self.assertEqual(first.delta.median_resolve_hours, -22)
        self.assertEqual(first.delta.escalation_rate_per_100, -2)

        second = by_id["EX-IMP-2"]
        self.assertEqual(second.issue_type, "Launch picker")
        self.assertEqual(second.unit, "launches")
        self.assertEqual(second.before.escalations, 4)
        self.assertEqual(second.after.escalations, 5)
        self.assertEqual(second.delta.escalations, 1)
        self.assertEqual(second.delta.repeats, 1)
        self.assertEqual(second.delta.median_resolve_hours, -2)
        self.assertEqual(second.delta.escalation_rate_per_100, 0.5)
        self.assertEqual(
            (date.fromisoformat(second.before.window_end) - date.fromisoformat(second.before.window_start)).days + 1,
            second.before.window_days,
        )

    def test_rates_use_the_pair_not_the_quarter_baseline(self):
        by_id = {pair.id: pair for pair in load_impact()["pairs"]}
        for area in CONFIG["areas"]:
            pair = next(item for item in by_id.values() if item.issue_type == area["name"])
            self.assertEqual(pair.before.escalation_rate_per_100, pair.before.escalations / pair.before.volume * 100)
            self.assertEqual(pair.after.escalation_rate_per_100, pair.after.escalations / pair.after.volume * 100)
            self.assertNotEqual(pair.before.escalation_rate_per_100, _quarter_baseline(area))
            self.assertNotEqual(pair.delta.escalation_rate_per_100, 0)

    def test_missing_field(self):
        payload = _payload()
        del payload["pairs"][0]["reached_on"]
        with self.assertRaises(ImpactMissingField) as caught:
            load_impact_from(payload)
        self.assertIn("reached_on", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "ImpactMissingField")

    def test_unlabeled_record_is_rejected(self):
        payload = _payload()
        payload["pairs"][0]["example"] = False
        with self.assertRaises(ImpactUnlabeled) as caught:
            load_impact_from(payload)
        self.assertEqual(caught.exception.failure_class, "ImpactUnlabeled")
        payload = _payload()
        payload["disclaimer"] = "Internal figures."
        with self.assertRaises(ImpactUnlabeled):
            load_impact_from(payload)

    def test_unknown_and_mismatched_issue_type(self):
        payload = _payload()
        payload["pairs"][0]["issue_type"] = "Billing"
        with self.assertRaises(UnknownIssueType) as caught:
            load_impact_from(payload)
        self.assertIn("Billing", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "UnknownIssueType")

        payload = _payload()
        payload["pairs"][0]["before"]["issue_type"] = "Template authoring"
        loaded = load_impact_from(payload)
        self.assertEqual(loaded["pairs"][0].issue_type, "Template authoring")

        payload = _payload()
        payload["pairs"][0]["after"]["issue_type"] = "Launch picker"
        with self.assertRaises(MismatchedIssueType) as caught:
            load_impact_from(payload)
        self.assertIn("Launch picker", str(caught.exception))
        self.assertIn("Template authoring", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "MismatchedIssueType")

    def test_windows_must_split_on_the_reached_day(self):
        payload = _payload()
        payload["pairs"][0]["before"]["window_end"] = "2026-07-01"
        with self.assertRaises(WindowOutOfOrder) as caught:
            load_impact_from(payload)
        self.assertIn("escalation management", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "WindowOutOfOrder")

        payload = _payload()
        payload["pairs"][0]["after"]["window_start"] = "2026-07-02"
        with self.assertRaises(WindowOutOfOrder) as caught:
            load_impact_from(payload)
        self.assertIn("2026-07-01", str(caught.exception))

        payload = _payload()
        payload["as_of"] = "2026-09-01"
        with self.assertRaises(WindowOutOfOrder):
            load_impact_from(payload)

    def test_windows_must_cover_the_same_number_of_days(self):
        payload = _payload()
        payload["pairs"][0]["after"]["window_end"] = "2026-09-27"
        with self.assertRaises(UnequalWindows) as caught:
            load_impact_from(payload)
        self.assertIn("equal windows", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "UnequalWindows")

    def test_counts_must_be_usable(self):
        payload = _payload()
        payload["pairs"][0]["before"]["repeats"] = 13
        with self.assertRaises(RepeatsExceedEscalations) as caught:
            load_impact_from(payload)
        self.assertEqual(caught.exception.failure_class, "RepeatsExceedEscalations")

        payload = _payload()
        payload["pairs"][1]["after"]["volume"] = 0
        with self.assertRaises(ImpactCountInvalid) as caught:
            load_impact_from(payload)
        self.assertIn("volume", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "ImpactCountInvalid")

        payload = _payload()
        payload["pairs"][1]["before"]["median_resolve_hours"] = -1
        with self.assertRaises(ImpactCountInvalid):
            load_impact_from(payload)

    def test_duplicate_pair_and_quarter_baseline_are_rejected(self):
        payload = _payload()
        payload["pairs"].append(json.loads(json.dumps(payload["pairs"][0])))
        with self.assertRaises(DuplicateImpactPair) as caught:
            load_impact_from(payload)
        self.assertIn("EX-IMP-1", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "DuplicateImpactPair")

        payload = _payload()
        payload["baseline_quarters"] = ["2026-Q1"]
        with self.assertRaises(QuarterBaselineRejected) as caught:
            load_impact_from(payload)
        self.assertIn("quarter baseline", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "QuarterBaselineRejected")

        payload = _payload()
        payload["pairs"][0]["owner"] = "Engineering"
        with self.assertRaises(ImpactUnexpectedField) as caught:
            load_impact_from(payload)
        self.assertEqual(caught.exception.failure_class, "ImpactUnexpectedField")

    def test_docs_keep_the_view_beside_the_baseline(self):
        impact = (ROOT / "docs" / "lesson-impact.md").read_text(encoding="utf-8")
        influence = (ROOT / "docs" / "measuring-influence.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("EX-IMP-1", impact)
        self.assertIn("EX-IMP-2", impact)
        self.assertIn("-8", impact)
        self.assertIn("+1", impact)
        self.assertIn("does not replace", impact.lower())
        self.assertIn("example data", impact.lower())
        self.assertIn("lesson-impact.md", influence)
        self.assertIn("does not replace", influence.lower())
        self.assertIn("docs/lesson-impact.md", readme)
        lowered = impact.lower()
        for phrase in BANNED:
            self.assertNotIn(phrase, lowered)


if __name__ == "__main__":
    unittest.main()
