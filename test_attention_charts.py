import importlib.util
import re
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lesson_events import load_attention
from lesson_metrics import AttentionInputInvalid, score_artifact, score_attention

ROOT = Path(__file__).resolve().parent
CHARTS = (
    "lesson-attention-portfolio.svg",
    "lesson-attention-weekly.svg",
    "lesson-attention-stalled.svg",
)
BANNED = ("interview", "hiring", "recruiter", "job search", "job-search")
DARK = ("#0f1420", "#161d2e")


def charts_module():
    spec = importlib.util.spec_from_file_location(
        "make_attention_charts", ROOT / "scripts" / "make_attention_charts.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def matplotlib_ready():
    try:
        import matplotlib  # noqa: F401
    except ImportError:
        return False
    return True


class LessonAttentionChartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = charts_module()
        cls.loaded = load_attention()
        cls.report = cls.mod.build_report(cls.loaded)

    def test_snapshot_matches_score_attention(self):
        official = {score.artifact_id: score for score in score_attention(self.loaded)["scores"]}
        self.assertEqual(
            [row["artifact_id"] for row in self.report["scores"]],
            list(official),
        )
        for row in self.report["scores"]:
            score = official[row["artifact_id"]]
            self.assertEqual(row["attention"], score.attention)
            self.assertEqual(row["freshness"], score.freshness)
            self.assertEqual(row["activity_score"], score.activity_score)
            self.assertEqual(row["engagement_score"], score.engagement_score)
            self.assertEqual(row["stalled"], score.stalled)
            self.assertEqual(row["done"], score.done)
            self.assertTrue(row["example"])
        self.assertIsNone(official["EX-ATT-1"].attention)
        self.assertTrue(official["EX-ATT-1"].done)
        self.assertFalse(official["EX-ATT-1"].stalled)
        self.assertEqual(official["EX-ATT-2"].attention, 6.75)
        self.assertTrue(official["EX-ATT-2"].stalled)
        self.assertEqual(official["EX-ATT-2"].days_since_milestone, 48)
        self.assertEqual(official["EX-ATT-3"].attention, 6.75)
        self.assertFalse(official["EX-ATT-3"].stalled)
        self.assertEqual(official["EX-ATT-4"].attention, 17.25)
        self.assertTrue(official["EX-ATT-4"].stalled)
        self.assertEqual(official["EX-ATT-4"].days_since_milestone, 90)
        self.assertEqual(
            [row["artifact_id"] for row in self.report["stalled"]],
            ["EX-ATT-2", "EX-ATT-4"],
        )
        self.assertEqual(self.report["scores_from"], "lesson_metrics.score_attention")
        self.assertEqual(self.report["stall_days"], 14)
        self.assertEqual(
            (self.report["freshness_weight"], self.report["activity_weight"], self.report["engagement_weight"]),
            (0.4, 0.3, 0.3),
        )

    def test_weekly_series_uses_score_artifact(self):
        first = self.report["weekly"][0]
        self.assertEqual(first["gap"], self.mod.GAP_AHEAD)
        self.assertIsNone(first["mean_attention"])
        self.assertIsNone(first["mean_freshness"])
        self.assertEqual(first["scored_artifact_ids"], [])
        waiting = next(artifact for artifact in self.loaded["artifacts"] if artifact.id == "EX-ATT-4")
        with self.assertRaises(AttentionInputInvalid):
            score_artifact(waiting, first["week_ending"])

        last = self.report["weekly"][-1]
        self.assertEqual(last["week_ending"], self.loaded["as_of"])
        self.assertEqual(last["gap"], self.mod.GAP_SCORED)
        scored = [
            score_artifact(artifact, self.loaded["as_of"])
            for artifact in self.loaded["artifacts"]
        ]
        scored = [score for score in scored if score.scored]
        mean = round(sum(score.attention for score in scored) / len(scored), 4)
        self.assertEqual(last["mean_attention"], mean)
        self.assertEqual(mean, 10.25)
        self.assertEqual(last["scored_artifact_ids"], ["EX-ATT-2", "EX-ATT-3", "EX-ATT-4"])
        self.assertEqual(last["unscored_artifact_ids"], ["EX-ATT-1"])
        self.assertEqual(self.report["weekly_from"], "lesson_metrics.score_artifact")
        self.assertGreater(first["milestone_events"], 0)

    def test_named_failures(self):
        with self.assertRaises(self.mod.AttentionChartInputInvalid) as missing:
            self.mod.load_for_charts(ROOT / "examples" / "missing-attention.json")
        self.assertEqual(missing.exception.failure_class, "AttentionChartInputInvalid")
        self.assertIn("not found", str(missing.exception))
        with self.assertRaises(self.mod.AttentionChartInputInvalid) as empty:
            self.mod.build_report({})
        self.assertEqual(empty.exception.failure_class, "AttentionChartInputInvalid")
        self.assertIn("artifacts", str(empty.exception))
        if not matplotlib_ready():
            if os.environ.get("CI"):
                self.fail("matplotlib is required in CI. Install requirements-dev.txt.")
            return
        with self.assertRaises(self.mod.AttentionChartFontMissing) as font:
            self.mod.register_inter(directories=[Path("/tmp/no-inter-fonts")])
        self.assertEqual(font.exception.failure_class, "AttentionChartFontMissing")
        self.assertIn("Inter", str(font.exception))

    def test_generator_writes_stamped_charts_and_exports(self):
        if not matplotlib_ready():
            if os.environ.get("CI"):
                self.fail("matplotlib is required in CI. Install requirements-dev.txt.")
            self.skipTest("matplotlib is not installed. pip install -r requirements-dev.txt")
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, "scripts/make_attention_charts.py", "--out", tmp],
                cwd=ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            for name in CHARTS:
                path = Path(tmp) / name
                self.assertTrue(path.is_file(), name)
                text = path.read_text(encoding="utf-8")
                self.assertIn("EXAMPLE DATA", text)
                self.assertIn("#f6f7fb", text)
                self.assertIn("Inter", text)
                for color in DARK:
                    self.assertNotIn(color, text)
                self.assertGreater(path.stat().st_size, 2000)
            portfolio = (Path(tmp) / CHARTS[0]).read_text(encoding="utf-8")
            weekly = (Path(tmp) / CHARTS[1]).read_text(encoding="utf-8")
            stalled = (Path(tmp) / CHARTS[2]).read_text(encoding="utf-8")
            self.assertIn("not scored", portfolio)
            self.assertIn("Example: discard warning was easy to miss", portfolio)
            self.assertIn("no index", weekly)
            self.assertIn(self.mod.GAP_AHEAD, weekly)
            self.assertIn("Example: hardware check still waiting", stalled)
            self.assertIn("Example: field check came back during the hold", stalled)
            self.assertNotIn("Example: pattern left with the architects", stalled)
            saved = json.loads((Path(tmp) / "lesson-attention.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["stamp"], "EXAMPLE DATA")
            self.assertEqual(saved["scores"], self.report["scores"])
            self.assertEqual(saved["weekly"], self.report["weekly"])
            scores = (Path(tmp) / "lesson-attention-scores.csv").read_text(encoding="utf-8")
            self.assertIn("EX-ATT-2", scores)
            self.assertIn("6.75", scores)
            self.assertIn("17.25", scores)
            weeks = (Path(tmp) / "lesson-attention-weekly.csv").read_text(encoding="utf-8")
            self.assertIn(self.mod.GAP_AHEAD, weeks)
            self.assertIn("10.25", weeks)

    def test_checked_in_charts_use_the_light_style(self):
        source = (ROOT / "scripts" / "make_attention_charts.py").read_text(encoding="utf-8")
        self.assertIn('PAGE = "#f6f7fb"', source)
        self.assertIn('"font.family": "Inter"', source)
        self.assertNotIn("def freshness", source)
        self.assertNotIn("def score_artifact", source)
        for color in DARK:
            self.assertNotIn(color, source)
        saved = json.loads((ROOT / "docs" / "images" / "lesson-attention.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["scores"], self.report["scores"])
        self.assertEqual(saved["weekly"], self.report["weekly"])
        self.assertEqual(saved["stamp"], "EXAMPLE DATA")
        for name in CHARTS:
            text = (ROOT / "docs" / "images" / name).read_text(encoding="utf-8")
            self.assertIn("EXAMPLE DATA", text)
            self.assertIn("#f6f7fb", text)
            self.assertIn("Inter", text)
            for color in DARK:
                self.assertNotIn(color, text)

    def test_docs_embed_the_charts_as_example_data(self):
        attention = (ROOT / "docs" / "lesson-attention.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        influence = (ROOT / "docs" / "measuring-influence.md").read_text(encoding="utf-8")
        for name in CHARTS:
            self.assertIn(name, attention)
        self.assertIn("scripts/make_attention_charts.py", attention)
        self.assertNotIn("scripts/make_attention_charts.py", readme)
        self.assertNotIn("requirements-dev.txt", readme)
        self.assertIn("lesson-attention-scores.csv", attention)
        self.assertIn("lesson-attention.json", attention)
        self.assertIn("lesson-attention.md", influence)
        self.assertIn("score_attention", attention)
        self.assertIn("score_artifact", attention)
        self.assertIn("lesson-attention-lifecycle.png", attention)
        self.assertIn("lesson-velocity-formula.png", attention)
        self.assertIn("## Stall rule", attention)
        self.assertIn("is_stalled", attention)
        overview = ROOT / "docs" / "images" / "lesson-attention-lifecycle.png"
        self.assertTrue(overview.is_file())
        self.assertGreater(overview.stat().st_size, 20000)
        self.assertIn(
            "![Example lesson attention: the created-to-held lifecycle, the 30-day hold, the 14-day stall rule, and the four example artifacts. Stamped example data.](docs/images/lesson-attention-lifecycle.png)",
            readme,
        )
        tags = re.findall(r'<img\s+[^>]*width="240"[^>]*>', readme)
        self.assertFalse(
            any("lesson-attention-lifecycle.png" in tag for tag in tags),
            "README should embed lesson-attention-lifecycle.png at full size, not as a thumbnail",
        )
        lowered = attention.lower()
        for phrase in BANNED:
            self.assertNotIn(phrase, lowered)


if __name__ == "__main__":
    unittest.main()
