import contextlib
import io
import json
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from lesson_graph import (
    EXAMPLE_LABEL, GRAPHML_NS, CommunityDidNotSettle, DuplicateGraphEvent,
    EmptyLessonGraph, GraphEdge, GraphNode, GraphRecordIncomplete, GraphValueUnexportable,
    IncidentGraphIncomplete, IncidentGraphUnlabeled, IncidentNodeMissing,
    LessonGraph, SharedComponentMissing, UnlabeledGraphRecord, _communities,
    analyze_graph, build_incident_graph, build_lesson_graph, graph_from_example,
    incident_graph_from_example, main, to_cypher, to_graphml, write_graph,
    write_incident_graph,
)

ROOT = Path(__file__).parent


class Record:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def _event(**kwargs):
    body = {"example": True, "label": EXAMPLE_LABEL, "track": "milestone", "detail": {}}
    body.update(kwargs)
    detail = body.pop("detail")
    return Record(detail=detail, **body)


def _artifact(artifact_id, events, **kwargs):
    body = {
        "id": artifact_id,
        "title": f"Example: {artifact_id}",
        "example": True,
        "label": EXAMPLE_LABEL,
        "events": events,
    }
    body.update(kwargs)
    return Record(**body)


def _loaded(artifacts):
    return {"example": True, "label": EXAMPLE_LABEL, "artifacts": artifacts}


def _edge(graph, kind, source=None, target=None):
    found = [
        edge for edge in graph.edges
        if edge.kind == kind
        and (source is None or edge.source == source)
        and (target is None or edge.target == target)
    ]
    return found


class LessonGraphExportTests(unittest.TestCase):
    def test_example_export_is_labeled_and_keeps_functions_apart(self):
        graph = graph_from_example()
        self.assertTrue(graph.example)
        self.assertEqual(graph.label, EXAMPLE_LABEL)
        self.assertGreaterEqual(len(graph.nodes), 8)
        for node in graph.nodes:
            if node.kind == "artifact":
                self.assertEqual(node.properties["title"], node.name)
        kinds = {node.kind for node in graph.nodes}
        self.assertEqual(kinds, {"artifact", "person", "team", "function"})
        functions = {node.name for node in graph.nodes if node.kind == "function"}
        self.assertEqual(functions, {"Training", "DC ops", "SAs", "PS", "FDEs"})
        people = {node.name for node in graph.nodes if node.kind == "person"}
        self.assertTrue({
            "Rowan Hale", "Quinn Ellis", "Sasha Vale", "Morgan Ibarra",
            "Casey Okonkwo", "Avery North", "Jules Perrin", "Noor Adel",
        } <= people)
        owns = _edge(graph, "owns", "person:Quinn Ellis", "artifact:EX-ATT-1")
        self.assertEqual(len(owns), 1)
        mentioned = _edge(graph, "mentioned", "person:Sasha Vale", "person:Morgan Ibarra")
        self.assertEqual(len(mentioned), 1)
        watches = _edge(graph, "watches", "person:Noor Adel", "artifact:EX-ATT-4")
        self.assertEqual(len(watches), 1)
        field = "team:Field / professional services engineers"
        self.assertEqual(_edge(graph, "carried_by", "function:PS", field)[0].target, field)
        self.assertEqual(_edge(graph, "carried_by", "function:FDEs", field)[0].target, field)
        joined = _edge(graph, "joined", "person:Sasha Vale", "artifact:EX-ATT-1")
        self.assertTrue(joined[0].properties["is_new_team"])
        self.assertTrue(joined[0].properties["is_new_collaborator"])
        morgan = _edge(graph, "joined", "person:Morgan Ibarra", "artifact:EX-ATT-1")
        self.assertFalse(morgan[0].properties["is_new_team"])
        rowan_teams = {edge.target for edge in _edge(graph, "member_of", "person:Rowan Hale")}
        self.assertEqual(rowan_teams, {"team:Engineering"})
        quinn_teams = {edge.target for edge in _edge(graph, "member_of", "person:Quinn Ellis")}
        self.assertEqual(quinn_teams, {"team:Support"})

    def test_cypher_and_graphml_are_example_text(self):
        graph = graph_from_example()
        cypher = to_cypher(graph)
        self.assertTrue(cypher.startswith("// EXAMPLE DATA\n"))
        self.assertIn("MERGE (n:Artifact {id: 'artifact:EX-ATT-1'})", cypher)
        self.assertIn("n.example = true", cypher)
        self.assertIn("n.data_label = 'example data'", cypher)
        self.assertIn("MERGE (a)-[r:HANDED_TO {id:", cypher)
        self.assertNotIn("bolt://", cypher)
        self.assertNotIn("neo4j://", cypher)
        self.assertNotIn("neo4j+s://", cypher)
        self.assertNotIn("password", cypher.lower())
        self.assertEqual(to_cypher(graph), cypher)

        xml = to_graphml(graph)
        self.assertIn("EXAMPLE DATA", xml)
        root = ET.fromstring(xml)
        ns = f"{{{GRAPHML_NS}}}"
        nodes = root.findall(f".//{ns}node")
        edges = root.findall(f".//{ns}edge")
        self.assertEqual(len(nodes), len(graph.nodes))
        self.assertEqual(len(edges), len(graph.edges))
        labels = [data.text for data in root.findall(f".//{ns}data") if data.get("key") == "data_label"]
        self.assertTrue(labels)
        self.assertTrue(all(label == EXAMPLE_LABEL for label in labels))

    def test_analysis_splits_the_example_into_four_components(self):
        graph = graph_from_example()
        analysis = analyze_graph(graph)
        self.assertEqual(len(analysis["components"]), 4)
        self.assertTrue(analysis["example"])
        by_id = {row.node_id: row for row in analysis["centrality"]}
        self.assertGreater(by_id["person:Quinn Ellis"].degree, by_id["person:Avery North"].degree)
        self.assertGreater(by_id["artifact:EX-ATT-1"].betweenness, 0)
        covered = []
        component_of = {}
        for component in analysis["components"]:
            covered.extend(component.members)
            for member in component.members:
                component_of[member] = component.id
        self.assertEqual(sorted(covered), sorted(node.id for node in graph.nodes))
        for community in analysis["communities"]:
            homes = {component_of[member] for member in community.members}
            self.assertEqual(len(homes), 1)
        self.assertTrue(any("artifact:EX-ATT-1" in community.members for community in analysis["communities"]))

    def test_handoff_team_comes_from_the_event(self):
        graph = build_lesson_graph(_loaded([
            _artifact("EX-1", [
                _event(
                    id="e1", type="handoff", at="2026-10-03", team="Engineering", actor="Ada Example",
                    detail={"function": "Training"},
                ),
            ]),
        ]))
        self.assertEqual(_edge(graph, "carried_by")[0].target, "team:Engineering")
        self.assertEqual(_edge(graph, "handed_to")[0].target, "function:Training")

    def test_link_to_an_artifact_is_kept_and_a_url_is_not_a_node(self):
        graph = build_lesson_graph(_loaded([
            _artifact("EX-1", [
                _event(id="e1", type="status_change", at="2026-10-01", team="Support", actor="Ada Example", detail={"state": "Opened"}),
                _event(id="e2", type="link_added", at="2026-10-02", team="Support", actor="Ada Example", detail={"link": "EX-2"}),
                _event(id="e3", type="link_added", at="2026-10-03", team="Support", actor="Ada Example", detail={"link": "https://example.test/note"}),
            ]),
            _artifact("EX-2", [
                _event(id="e4", type="status_change", at="2026-10-01", team="Support", actor="Bea Example", detail={"state": "Opened"}),
            ]),
        ]))
        self.assertEqual(len(_edge(graph, "links", "artifact:EX-1", "artifact:EX-2")), 1)
        self.assertFalse(any(node.id.startswith("artifact:https://") for node in graph.nodes))
        self.assertEqual(len(_edge(graph, "acted_on", "person:Ada Example", "artifact:EX-1")), 3)

    def test_names_with_quotes_stay_inside_cypher_strings(self):
        graph = build_lesson_graph(_loaded([
            _artifact("EX-1", [
                _event(id="e1", type="comment", at="2026-10-01", team="Support", actor="Ada O'Brien", track="engagement"),
            ]),
        ]))
        cypher = to_cypher(graph)
        self.assertIn("'person:Ada O''Brien'", cypher)
        self.assertIn("n.name = 'Ada O''Brien'", cypher)
        root = ET.fromstring(to_graphml(graph))
        ids = [node.get("id") for node in root.findall(f".//{{{GRAPHML_NS}}}node")]
        self.assertIn("person:Ada O'Brien", ids)

    def test_path_and_star_centrality(self):
        path = LessonGraph(
            nodes=tuple(GraphNode(id=name, kind="person", name=name) for name in ("A", "B", "C")),
            edges=(
                GraphEdge(id="e1", kind="mentioned", source="A", target="B"),
                GraphEdge(id="e2", kind="mentioned", source="B", target="C"),
            ),
        )
        scores = {row.node_id: row for row in analyze_graph(path)["centrality"]}
        self.assertEqual(scores["B"].degree, 2)
        self.assertEqual(scores["B"].degree_centrality, 1)
        self.assertEqual(scores["A"].degree_centrality, 0.5)
        self.assertAlmostEqual(scores["B"].betweenness, 1)
        self.assertEqual(scores["A"].betweenness, 0)
        self.assertEqual(scores["C"].betweenness, 0)

        star_nodes = tuple(GraphNode(id=name, kind="person", name=name) for name in ("C", "L1", "L2", "L3"))
        star = LessonGraph(
            nodes=star_nodes,
            edges=tuple(
                GraphEdge(id=f"e{index}", kind="mentioned", source="C", target=leaf)
                for index, leaf in enumerate(("L1", "L2", "L3"), start=1)
            ),
        )
        star_scores = {row.node_id: row for row in analyze_graph(star)["centrality"]}
        self.assertAlmostEqual(star_scores["C"].betweenness, 1)
        self.assertEqual(star_scores["C"].degree_centrality, 1)
        self.assertAlmostEqual(star_scores["L1"].degree_centrality, 1 / 3)
        self.assertEqual(star_scores["L1"].betweenness, 0)

    def test_two_separate_pairs_are_two_communities(self):
        graph = LessonGraph(
            nodes=tuple(GraphNode(id=name, kind="person", name=name) for name in ("A", "B", "C", "D")),
            edges=(
                GraphEdge(id="e1", kind="mentioned", source="A", target="B"),
                GraphEdge(id="e2", kind="mentioned", source="C", target="D"),
            ),
        )
        analysis = analyze_graph(graph)
        self.assertEqual(len(analysis["components"]), 2)
        self.assertEqual(len(analysis["communities"]), 2)
        groups = {community.members for community in analysis["communities"]}
        self.assertEqual(groups, {("A", "B"), ("C", "D")})

    def test_label_propagation_that_stops_early_raises(self):
        with self.assertRaises(CommunityDidNotSettle) as caught:
            _communities(["A", "B"], {"A": {"B"}, "B": {"A"}}, steps=0)
        self.assertEqual(caught.exception.failure_class, "CommunityDidNotSettle")

    def test_unlabeled_incomplete_duplicate_and_empty_records(self):
        payload = _loaded([
            _artifact("EX-1", [_event(id="e1", type="comment", at="2026-10-01", team="Support", actor="Ada Example")]),
        ])
        payload["example"] = False
        with self.assertRaises(UnlabeledGraphRecord) as caught:
            build_lesson_graph(payload)
        self.assertEqual(caught.exception.failure_class, "UnlabeledGraphRecord")

        missing = _loaded([
            _artifact("EX-1", [_event(id="e1", type="comment", at="2026-10-01", team="Support", actor="")]),
        ])
        with self.assertRaises(GraphRecordIncomplete) as caught:
            build_lesson_graph(missing)
        self.assertIn("actor", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "GraphRecordIncomplete")

        duplicate = _loaded([
            _artifact("EX-1", [
                _event(id="e1", type="comment", at="2026-10-01", team="Support", actor="Ada Example"),
                _event(id="e1", type="comment", at="2026-10-02", team="Support", actor="Ada Example"),
            ]),
        ])
        with self.assertRaises(DuplicateGraphEvent) as caught:
            build_lesson_graph(duplicate)
        self.assertEqual(caught.exception.failure_class, "DuplicateGraphEvent")

        with self.assertRaises(EmptyLessonGraph) as caught:
            build_lesson_graph(_loaded([]))
        self.assertEqual(caught.exception.failure_class, "EmptyLessonGraph")

        messy = _loaded([
            _artifact(
                "EX-1",
                [_event(id="e1", type="comment", at="2026-10-01", team="Support", actor="Ada Example")],
                stalled="yes",
            ),
        ])
        with self.assertRaises(GraphValueUnexportable) as caught:
            build_lesson_graph(messy)
        self.assertEqual(caught.exception.failure_class, "GraphValueUnexportable")

    def test_writer_and_cli_stamp_example_data(self):
        import tempfile
        graph = graph_from_example()
        with tempfile.TemporaryDirectory() as directory:
            written = write_graph(graph, directory)
            names = sorted(path.name for path in written)
            self.assertEqual(names, ["lesson-graph.analysis.json", "lesson-graph.cypher", "lesson-graph.graphml"])
            analysis = json.loads((Path(directory) / "lesson-graph.analysis.json").read_text(encoding="utf-8"))
            self.assertTrue(analysis["example"])
            self.assertEqual(analysis["label"], EXAMPLE_LABEL)
            self.assertIn("example", analysis["disclaimer"].lower())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["--out", directory]), 0)
            cypher = (Path(directory) / "lesson-graph.cypher").read_text(encoding="utf-8")
            self.assertIn("EXAMPLE DATA", cypher)

    def test_docs_link_the_graph_export(self):
        attention = (ROOT / "docs" / "lesson-attention.md").read_text(encoding="utf-8")
        velocity = (ROOT / "docs" / "lesson-velocity.md").read_text(encoding="utf-8")
        itil = (ROOT / "docs" / "itil-mapping.md").read_text(encoding="utf-8")
        self.assertIn("lesson_graph", attention)
        self.assertIn("GraphML", attention)
        self.assertIn("Cypher", attention)
        self.assertIn("CommunityDidNotSettle", attention)
        self.assertIn("example data", attention.lower())
        self.assertIn("lesson-attention.md", velocity)
        self.assertIn("GraphML", velocity)
        self.assertIn("lesson-attention.md", itil)
        self.assertIn("GraphML", itil)

    def test_graph_module_does_not_import_lesson_metrics(self):
        source = (ROOT / "lesson_graph.py").read_text(encoding="utf-8")
        self.assertNotIn("lesson_metrics", source)
        self.assertNotIn("HANDOFF_TEAMS", source)
        self.assertNotIn("score_attention", source)
        completed = subprocess.run(
            [sys.executable, "-c", "import lesson_graph, sys; raise SystemExit(int('lesson_metrics' in sys.modules))"],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)


EXAMPLE = ROOT / "examples" / "escalation-to-incident.example.json"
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


def _incident_payload():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


class IncidentGraphTests(unittest.TestCase):
    def test_example_tickets_cluster_on_the_component_and_link_to_inc_441(self):
        graph = incident_graph_from_example()
        self.assertTrue(graph.example)
        self.assertEqual(graph.label, EXAMPLE_LABEL)
        kinds = {node.kind for node in graph.nodes}
        self.assertEqual(kinds, {"ticket", "incident", "component"})
        self.assertIsNotNone(graph.node("incident:INC-441"))
        component = graph.node("component:shared-infra")
        self.assertEqual(component.properties["firmware"], "nic-fw-4.2.7")
        self.assertEqual(component.properties["region"], "us-west-a")
        self.assertEqual(component.properties["release"], "cluster-image-2026.11.12")
        self.assertEqual(component.properties["gpu_type"], "gpu-type-80g")
        linked = ("TCK-18421", "TCK-18467", "TCK-18502")
        for ticket_id in linked:
            node = graph.node(f"ticket:{ticket_id}")
            self.assertTrue(node.properties["linked"])
            self.assertTrue(node.properties["signature_complete"])
            self.assertFalse(node.properties["missed_early_signal"])
            self.assertEqual(len(_edge(graph, "child_of", f"ticket:{ticket_id}", "incident:INC-441")), 1)
            self.assertEqual(len(_edge(graph, "shares_component", f"ticket:{ticket_id}", "component:shared-infra")), 1)
        self.assertEqual(len(_edge(graph, "evidenced_in", "component:shared-infra", "incident:INC-441")), 1)
        self.assertEqual(len(_edge(graph, "child_of")), 3)
        self.assertEqual(len(_edge(graph, "shares_component")), 3)

    def test_missed_early_ticket_is_distinct_and_unlinked(self):
        graph = incident_graph_from_example()
        missed = graph.node("ticket:TCK-18390")
        self.assertIsNotNone(missed)
        self.assertTrue(missed.properties["missed_early_signal"])
        self.assertFalse(missed.properties["linked"])
        self.assertFalse(missed.properties["signature_complete"])
        self.assertEqual(missed.properties["customer_name"], "Helio Labs")
        self.assertFalse(_edge(graph, "child_of", "ticket:TCK-18390"))
        self.assertFalse(_edge(graph, "shares_component", "ticket:TCK-18390"))
        analysis = analyze_graph(graph)
        self.assertEqual(len(analysis["components"]), 2)
        homes = {member: component.id for component in analysis["components"] for member in component.members}
        self.assertNotEqual(homes["ticket:TCK-18390"], homes["incident:INC-441"])
        self.assertEqual(homes["ticket:TCK-18421"], homes["incident:INC-441"])
        self.assertEqual(homes["component:shared-infra"], homes["incident:INC-441"])

    def test_export_is_stamped_example_data(self):
        graph = incident_graph_from_example(EXAMPLE)
        cypher = to_cypher(graph)
        self.assertTrue(cypher.startswith("// EXAMPLE DATA"))
        self.assertIn("MERGE (n:Incident {id: 'incident:INC-441'})", cypher)
        self.assertIn("MERGE (n:Ticket {id: 'ticket:TCK-18390'})", cypher)
        self.assertIn("SHARES_COMPONENT", cypher)
        self.assertIn("CHILD_OF", cypher)
        self.assertNotIn("bolt://", cypher)
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            written = write_incident_graph(graph, directory)
            names = sorted(path.name for path in written)
            self.assertEqual(names, [
                "incident-graph.analysis.json",
                "incident-graph.cypher",
                "incident-graph.graphml",
            ])
            xml = (Path(directory) / "incident-graph.graphml").read_text(encoding="utf-8")
            self.assertIn("EXAMPLE DATA", xml)
            self.assertIn("incident-graph", xml)

    def test_named_failures(self):
        payload = _incident_payload()
        payload["stamp"] = "live"
        with self.assertRaises(IncidentGraphUnlabeled) as unlabeled:
            build_incident_graph(payload)
        self.assertEqual(unlabeled.exception.failure_class, "IncidentGraphUnlabeled")

        payload = _incident_payload()
        del payload["incident"]
        with self.assertRaises(IncidentNodeMissing) as missing:
            build_incident_graph(payload)
        self.assertEqual(missing.exception.failure_class, "IncidentNodeMissing")

        payload = _incident_payload()
        del payload["shared_infra"]["firmware"]
        with self.assertRaises(SharedComponentMissing) as component:
            build_incident_graph(payload)
        self.assertEqual(component.exception.failure_class, "SharedComponentMissing")
        self.assertIn("firmware", str(component.exception))

        payload = _incident_payload()
        payload["tickets"] = []
        with self.assertRaises(IncidentGraphIncomplete) as incomplete:
            build_incident_graph(payload)
        self.assertEqual(incomplete.exception.failure_class, "IncidentGraphIncomplete")

        with self.assertRaises(IncidentGraphIncomplete) as absent:
            incident_graph_from_example(ROOT / "examples" / "missing-escalation-to-incident.json")
        self.assertEqual(absent.exception.failure_class, "IncidentGraphIncomplete")

    def test_docs_embed_the_graph_figure(self):
        doc = (ROOT / "docs" / "escalation-to-incident.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        image = "escalation-to-incident-graph.png"
        self.assertIn(image, doc)
        self.assertIn("incident_graph_from_example", doc)
        self.assertIn("IncidentNodeMissing", doc)
        self.assertIn("SharedComponentMissing", doc)
        self.assertIn("TCK-18390", doc)
        self.assertNotIn(image, readme)
        path = ROOT / "docs" / "images" / image
        self.assertTrue(path.is_file())
        self.assertGreater(path.stat().st_size, 20000)
        for phrase in BANNED:
            self.assertNotIn(phrase, doc.lower())
            self.assertNotIn(phrase, (ROOT / "scripts" / "make_incident_graph_chart.py").read_text(encoding="utf-8").lower())


if __name__ == "__main__":
    unittest.main()
