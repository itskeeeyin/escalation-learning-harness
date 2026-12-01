import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
CHARTS = (
    "learning-loop.svg",
    "measuring-influence.svg",
    "main-players.svg",
    "benefits-and-limits.svg",
    "integrations.svg",
)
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
PHRASES = {
    "learning-loop.svg": ("Case evidence", "Proposed production feedback loop"),
    "measuring-influence.svg": ("How influence is measured", "Baseline, in the first 30"),
    "main-players.svg": ("Who owns each decision", "Verification rule"),
    "benefits-and-limits.svg": ("Accountability after recovery", "Simulated results"),
    "integrations.svg": ("Inbound adapters", "Human approval"),
}


def diagrams_module():
    spec = importlib.util.spec_from_file_location(
        "make_process_diagrams",
        ROOT / "scripts" / "make_process_diagrams.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def diagram_deps_ready():
    try:
        import open_diagram  # noqa: F401
        import cairosvg  # noqa: F401
    except ImportError:
        return False
    return True


class ProcessDiagramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = diagrams_module()

    def test_named_failures(self):
        with self.assertRaises(self.mod.ProcessDiagramUnknown) as unknown:
            self.mod.write_diagrams(tempfile.gettempdir(), names=["not-a-diagram.svg"])
        self.assertEqual(unknown.exception.failure_class, "ProcessDiagramUnknown")
        self.assertIn("not-a-diagram.svg", str(unknown.exception))

    def test_script_uses_the_light_style(self):
        source = (ROOT / "scripts" / "make_process_diagrams.py").read_text(encoding="utf-8")
        shared = (ROOT / "scripts" / "diagram_render.py").read_text(encoding="utf-8")
        self.assertIn('PAGE = "#f6f7fb"', shared)
        self.assertIn("Inter", shared)
        self.assertIn("cairosvg", shared)
        self.assertIn("ChromeHeadlessDidNotFinish", shared)
        self.assertIn("legend=False", source)
        for color in DARK:
            self.assertNotIn(color, source)
            self.assertNotIn(color, shared)

    def test_docs_embed_the_diagrams(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for name in CHARTS:
            path = ROOT / "docs" / "images" / name
            self.assertTrue(path.is_file(), name)
            self.assertGreater(path.stat().st_size, 10000)
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertIn("#f6f7fb", text)
            for color in DARK:
                self.assertNotIn(color, text)
            for phrase in PHRASES[name]:
                self.assertIn(phrase, text)
            if name == "learning-loop.svg":
                self.assertIn(name, readme)
            if name == "main-players.svg":
                self.assertIn(name, readme)
            if name == "benefits-and-limits.svg":
                self.assertIn(name, readme)
            if name == "measuring-influence.svg":
                self.assertIn(name, readme)
                influence = (ROOT / "docs" / "measuring-influence.md").read_text(encoding="utf-8")
                self.assertIn(name, influence)
            if name == "integrations.svg":
                integrations = (ROOT / "docs" / "integrations.md").read_text(encoding="utf-8")
                self.assertIn(name, integrations)
        design = (ROOT / "docs" / "design.md").read_text(encoding="utf-8")
        self.assertIn("scripts/make_process_diagrams.py", design)
        for label, body in (
            ("README.md", readme),
            ("scripts/make_process_diagrams.py", (ROOT / "scripts" / "make_process_diagrams.py").read_text(encoding="utf-8")),
        ):
            lowered = body.lower()
            for phrase in BANNED:
                self.assertNotIn(phrase, lowered, f"{phrase} in {label}")

    def test_generator_writes_svgs(self):
        if not diagram_deps_ready():
            if os.environ.get("CI"):
                self.fail("open-diagram and cairosvg are required in CI. Install requirements-dev.txt.")
            self.skipTest("open-diagram or cairosvg is not installed. pip install -r requirements-dev.txt")
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, "scripts/make_process_diagrams.py", "--out", tmp],
                cwd=ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            for name in CHARTS:
                path = Path(tmp) / name
                self.assertTrue(path.is_file(), name)
                self.assertGreater(path.stat().st_size, 10000)
                text = path.read_text(encoding="utf-8", errors="ignore")
                self.assertIn("#f6f7fb", text)


class IncidentGraphChartTests(unittest.TestCase):
    def test_generator_writes_png(self):
        if not diagram_deps_ready():
            if os.environ.get("CI"):
                self.fail("open-diagram and cairosvg are required in CI. Install requirements-dev.txt.")
            self.skipTest("open-diagram or cairosvg is not installed. pip install -r requirements-dev.txt")
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, "scripts/make_incident_graph_chart.py", "--out", tmp],
                cwd=ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            path = Path(tmp) / "escalation-to-incident-graph.png"
            self.assertTrue(path.is_file())
            self.assertGreater(path.stat().st_size, 20000)
            svg = Path(tmp) / "escalation-to-incident-graph.svg"
            self.assertTrue(svg.is_file())
            text = svg.read_text(encoding="utf-8", errors="ignore")
            self.assertIn("EXAMPLE DATA", text)
            self.assertIn("#f6f7fb", text)
            self.assertIn("TCK-18390", text)
            self.assertIn("INC-441", text)


if __name__ == "__main__":
    unittest.main()
