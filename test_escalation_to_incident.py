import importlib.util
import re
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
CHARTS = (
    "escalation-to-incident-swimlane.png",
    "escalation-to-incident-funnel.png",
)
EXAMPLE = ROOT / "examples" / "escalation-to-incident.example.json"
DOCS = ROOT / "docs" / "escalation-to-incident.md"
BANNED = (
    "interview",
    "hiring manager",
    "hiring-manager",
    "job search",
    "job-search",
    "recruiter",
    "how i'd",
    "how i would",
    "crusoe",
)
DARK = ("#0f1420", "#161d2e")
PHASES = (
    "Single escalation",
    "Pattern detection",
    "Handoff to incident management",
    "During the incident",
    "Restoration and per-account confirmation",
    "Retro",
)


def charts_module():
    spec = importlib.util.spec_from_file_location(
        "make_escalation_to_incident_charts",
        ROOT / "scripts" / "make_escalation_to_incident_charts.py",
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


def diagram_deps_ready():
    try:
        import open_diagram  # noqa: F401
        import cairosvg  # noqa: F401
    except ImportError:
        return False
    return True


class EscalationToIncidentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = charts_module()
        cls.data = cls.mod.load_example(EXAMPLE)

    def test_example_file_is_labeled_and_invented(self):
        self.assertTrue(self.data["example"])
        self.assertEqual(self.data["stamp"], "EXAMPLE DATA")
        self.assertIn("EXAMPLE DATA", self.data["disclaimer"])
        self.assertEqual(self.data["context"], "fictional GPU cloud")
        self.assertGreaterEqual(len(self.data["customers"]), 2)
        for customer in self.data["customers"]:
            self.assertTrue(customer["invented"])
            self.assertTrue(customer["name"])
        funnel = self.data["funnel"]
        self.assertEqual(funnel["tickets"], 300)
        self.assertEqual(funnel["incidents"], 5)
        self.assertEqual(
            funnel["escalations"] - funnel["incidents"],
            funnel["escalations_needing_pattern_review"],
        )
        self.assertEqual(funnel["escalations_needing_pattern_review"], 23)
        metric = self.data["time_to_detect_pattern"]
        self.assertEqual(metric["minutes"], 501)
        self.assertEqual(metric["label"], "8h 21m")
        self.assertEqual(len(self.data["phases"]), 6)
        self.assertEqual(
            self.data["incident"]["child_tickets"],
            ["TCK-18421", "TCK-18467", "TCK-18502"],
        )

    def test_named_failures(self):
        with self.assertRaises(self.mod.IncidentChartInputInvalid) as missing:
            self.mod.load_example(ROOT / "examples" / "missing-escalation-to-incident.json")
        self.assertEqual(missing.exception.failure_class, "IncidentChartInputInvalid")
        self.assertIn("not found", str(missing.exception))
        with tempfile.TemporaryDirectory() as tmp:
            unlabeled = Path(tmp) / "unlabeled.json"
            payload = dict(self.data)
            payload["stamp"] = "live"
            payload["example"] = False
            unlabeled.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(self.mod.IncidentChartInputInvalid) as label:
                self.mod.load_example(unlabeled)
            self.assertEqual(label.exception.failure_class, "IncidentChartInputInvalid")
            self.assertIn("EXAMPLE DATA", str(label.exception))
        from diagram_render import CairoSvgMissing, OpenDiagramMissing

        self.assertEqual(OpenDiagramMissing("x").failure_class, "OpenDiagramMissing")
        self.assertEqual(CairoSvgMissing("x").failure_class, "CairoSvgMissing")
        self.assertIn("ChromeHeadlessDidNotFinish", (ROOT / "scripts" / "diagram_render.py").read_text(encoding="utf-8"))

    def test_docs_embed_the_charts_as_example_data(self):
        doc = DOCS.read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        tags = re.findall(r'<img\s+[^>]*width="240"[^>]*>', readme)
        for name in CHARTS:
            self.assertIn(name, doc)
            image = ROOT / "docs" / "images" / name
            self.assertTrue(image.is_file(), name)
            self.assertGreater(image.stat().st_size, 20000)
            self.assertTrue(
                any(name in tag for tag in tags),
                f"README should show {name} as a 240px thumbnail",
            )
        self.assertNotIn("![Example swimlane", readme)
        self.assertNotIn("![Example weekly funnel", readme)
        self.assertIn("scripts/make_escalation_to_incident_charts.py", doc)
        self.assertIn("docs/escalation-to-incident.md", readme)
        self.assertIn("examples/escalation-to-incident.example.json", doc)
        for phase in PHASES:
            self.assertIn(phase, doc)
        self.assertIn("Incident manager", doc)
        self.assertIn("Escalation manager", doc)
        self.assertIn("key-account", doc.lower())
        self.assertIn("8h 21m", doc)
        self.assertIn("EXAMPLE DATA", doc.upper())
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        start = readme.index("## Escalation or incident? How one becomes the other")
        end = readme.index("## Walk the case")
        new_readme = readme[start:end]
        influence = (ROOT / "docs" / "measuring-influence.md").read_text(encoding="utf-8")
        self.assertIn("{case_id}-learning-record.json", influence)
        self.assertIn("ordinary JSON", influence)
        self.assertNotIn("Why exportable JSON", readme)
        self.assertNotIn("<details>", readme)
        for label, body in (
            (DOCS.name, DOCS.read_text(encoding="utf-8")),
            (EXAMPLE.name, EXAMPLE.read_text(encoding="utf-8")),
            ("README.md new section", new_readme),
            (
                "scripts/make_escalation_to_incident_charts.py",
                (ROOT / "scripts" / "make_escalation_to_incident_charts.py").read_text(encoding="utf-8"),
            ),
        ):
            lowered = body.lower()
            for phrase in BANNED:
                self.assertNotIn(phrase, lowered, f"{phrase} in {label}")

    def test_script_uses_the_light_style(self):
        source = (ROOT / "scripts" / "make_escalation_to_incident_charts.py").read_text(encoding="utf-8")
        shared = (ROOT / "scripts" / "diagram_render.py").read_text(encoding="utf-8")
        self.assertIn('PAGE = "#f6f7fb"', shared)
        self.assertIn("Inter", shared)
        self.assertIn('STAMP = "EXAMPLE DATA"', shared)
        self.assertIn("cairosvg", shared)
        self.assertIn("png=False", shared)
        self.assertIn("ChromeHeadlessDidNotFinish", shared)
        for color in (self.mod.BLUE, self.mod.PURPLE, self.mod.GREEN, self.mod.ORANGE):
            self.assertIn(color, shared)
        for color in DARK:
            self.assertNotIn(color, source)
            self.assertNotIn(color, shared)

    def test_generator_writes_pngs(self):
        if not diagram_deps_ready():
            if os.environ.get("CI"):
                self.fail("open-diagram and cairosvg are required in CI. Install requirements-dev.txt.")
            self.skipTest("open-diagram or cairosvg is not installed. pip install -r requirements-dev.txt")
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, "scripts/make_escalation_to_incident_charts.py", "--out", tmp],
                cwd=ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            for name in CHARTS:
                path = Path(tmp) / name
                self.assertTrue(path.is_file(), name)
                self.assertGreater(path.stat().st_size, 20000)


if __name__ == "__main__":
    unittest.main()
