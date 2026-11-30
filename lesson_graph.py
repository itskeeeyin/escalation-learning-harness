"""Cypher and GraphML export for lesson events, plus an incident graph view.

The export is text. It does not open a socket, and this project does not run
a graph database. Centrality and communities are calculated here, in Python.

The lesson-event input is a loaded event file. This module does not score
attention and does not read the handoff map. A handoff already carries its
function string and its team. People and dates in the example file are
invented.

The incident graph is a separate view: related tickets cluster on a shared
component node (firmware, region, release, and GPU type) and link to a
parent incident. An unlinked missed early ticket stays off that cluster.
"""
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

EXAMPLE_LABEL = "example data"
EXAMPLE_STAMP = "EXAMPLE DATA"
ROOT = Path(__file__).parent
INCIDENT_EXAMPLE = ROOT / "examples" / "escalation-to-incident.example.json"
SHARED_INFRA_FIELDS = ("firmware", "region", "release", "gpu_type")
DEFAULT_CYPHER_INTRO = (
    "// EXAMPLE DATA",
    "// Invented people and synthetic dates. This script is a text export of lesson events.",
    "// It does not connect to a database. This project does not run Neo4j or any other graph server.",
    "// Every node and relationship is labeled example data.",
    "",
)
INCIDENT_CYPHER_INTRO = (
    "// EXAMPLE DATA",
    "// Invented customers and synthetic tickets. This script is a text export of the example incident graph.",
    "// It does not connect to a database. This project does not run Neo4j or any other graph server.",
    "// Every node and relationship is labeled example data.",
    "",
)
GRAPHML_NS = "http://graphml.graphdrawing.org/xmlns"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
_CYPHER_LABEL = {
    "artifact": "Artifact",
    "person": "Person",
    "team": "Team",
    "function": "Function",
    "ticket": "Ticket",
    "incident": "Incident",
    "component": "Component",
}
_CYPHER_REL = {
    "acted_on": "ACTED_ON",
    "member_of": "MEMBER_OF",
    "owns": "OWNS",
    "assigned": "ASSIGNED",
    "handed_to": "HANDED_TO",
    "carried_by": "CARRIED_BY",
    "mentioned": "MENTIONED",
    "watches": "WATCHES",
    "joined": "JOINED",
    "links": "LINKS",
    "shares_component": "SHARES_COMPONENT",
    "child_of": "CHILD_OF",
    "evidenced_in": "EVIDENCED_IN",
}


class LessonGraphFailure(Exception):
    """Base class. ``failure_class`` is the class name."""

    def __init__(self, message):
        self.failure_class = type(self).__name__
        super().__init__(message)


class UnlabeledGraphRecord(LessonGraphFailure):
    pass


class GraphRecordIncomplete(LessonGraphFailure):
    pass


class DuplicateGraphEvent(LessonGraphFailure):
    pass


class EmptyLessonGraph(LessonGraphFailure):
    pass


class GraphValueUnexportable(LessonGraphFailure):
    pass


class CommunityDidNotSettle(LessonGraphFailure):
    pass


class IncidentGraphUnlabeled(LessonGraphFailure):
    pass


class IncidentNodeMissing(LessonGraphFailure):
    pass


class SharedComponentMissing(LessonGraphFailure):
    pass


class IncidentGraphIncomplete(LessonGraphFailure):
    pass


@dataclass(frozen=True)
class GraphNode:
    id: str
    kind: str
    name: str
    properties: dict = field(default_factory=dict)

    def as_dict(self):
        body = {"id": self.id, "kind": self.kind, "name": self.name, "example": True, "label": EXAMPLE_LABEL}
        body.update(self.properties)
        return body


@dataclass(frozen=True)
class GraphEdge:
    id: str
    kind: str
    source: str
    target: str
    properties: dict = field(default_factory=dict)

    def as_dict(self):
        body = {
            "id": self.id,
            "kind": self.kind,
            "source": self.source,
            "target": self.target,
            "example": True,
            "label": EXAMPLE_LABEL,
        }
        body.update(self.properties)
        return body


@dataclass(frozen=True)
class LessonGraph:
    nodes: tuple
    edges: tuple
    example: bool = True
    label: str = EXAMPLE_LABEL
    graph_id: str = "lesson-events"
    export_note: str = "EXAMPLE DATA. Invented names. Export of lesson events. Not a live graph."
    cypher_intro: tuple = DEFAULT_CYPHER_INTRO

    def node(self, node_id):
        for item in self.nodes:
            if item.id == node_id:
                return item
        return None


@dataclass(frozen=True)
class Centrality:
    node_id: str
    degree: int
    weighted_degree: int
    degree_centrality: float
    betweenness: float

    def as_dict(self):
        return {
            "id": self.node_id,
            "degree": self.degree,
            "weighted_degree": self.weighted_degree,
            "degree_centrality": self.degree_centrality,
            "betweenness": self.betweenness,
        }


@dataclass(frozen=True)
class Community:
    id: str
    members: tuple

    def as_dict(self):
        return {"id": self.id, "members": list(self.members)}


def _require_label(record, where):
    example = record["example"] if isinstance(record, dict) else getattr(record, "example", None)
    label = record["label"] if isinstance(record, dict) else getattr(record, "label", None)
    if example is not True or label != EXAMPLE_LABEL:
        raise UnlabeledGraphRecord(f"{where} must be labeled example data.")


def _text(value, where, field_name):
    if not isinstance(value, str) or not value.strip():
        raise GraphRecordIncomplete(f"{where} is missing {field_name}.")
    return value


def _day(value, where):
    text = _text(value, where, "at")
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise GraphRecordIncomplete(f"{where} needs a YYYY-MM-DD date.") from exc
    return text


def _scalar(value, where):
    if isinstance(value, bool) or isinstance(value, (int, float, str)):
        if isinstance(value, float) and value != value:
            raise GraphValueUnexportable(f"{where} has a value that cannot be written.")
        return value
    raise GraphValueUnexportable(f"{where} has a value that is not text, a number, or a boolean.")


def _flag(event, name):
    detail = _detail(event)
    if isinstance(detail.get(name), bool):
        return detail[name]
    value = _attr(event, name)
    return value if isinstance(value, bool) else None


def _text_attr(event, name):
    detail = _detail(event)
    if isinstance(detail.get(name), str) and detail[name].strip():
        return detail[name]
    value = _attr(event, name)
    return value if isinstance(value, str) and value.strip() else None


def _detail(event):
    detail = getattr(event, "detail", None) or {}
    if not isinstance(detail, dict):
        raise GraphValueUnexportable(f"Event {getattr(event, 'id', '?')} detail is not a record.")
    return detail


def _attr(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _memberships(event):
    """Teams recorded for the people on one event.

    On owner_assigned the team belongs to the owner. The actor does not join
    that team from this event. Other events use the team on the event for the
    actor, and a mention or a watcher can name a second person.
    """
    detail = _detail(event)
    if event.type == "owner_assigned":
        owner = detail.get("owner")
        if not isinstance(owner, str) or not owner.strip():
            raise GraphRecordIncomplete(f"Event {event.id} is missing owner.")
        return [(owner, event.team)]
    if event.type == "mention":
        mentioned = detail.get("mentioned")
        if not isinstance(mentioned, str) or not mentioned.strip():
            raise GraphRecordIncomplete(f"Event {event.id} is missing mentioned.")
        team = detail.get("mentioned_team") or event.team
        return [(event.actor, event.team), (mentioned, team)]
    if event.type == "watcher_added":
        watcher = detail.get("watcher") or event.actor
        if not isinstance(watcher, str) or not watcher.strip():
            raise GraphRecordIncomplete(f"Event {event.id} is missing watcher.")
        team = detail.get("watcher_team") or event.team
        rows = [(watcher, team)]
        if event.actor != watcher:
            rows.append((event.actor, event.team))
        return rows
    return [(event.actor, event.team)]


def _node_id(kind, name):
    return f"{kind}:{name}"


def build_lesson_graph(loaded):
    """Build a directed graph from a loaded lesson-event file."""
    if not isinstance(loaded, dict):
        raise GraphRecordIncomplete("Lesson graph input must be a record with artifacts.")
    _require_label(loaded, "Lesson graph file")
    artifacts = loaded.get("artifacts")
    if not isinstance(artifacts, (list, tuple)) or not artifacts:
        raise EmptyLessonGraph("Lesson graph file needs at least one artifact.")

    nodes = {}
    edges = []
    seen_events = set()
    pending_links = []
    membership = {}

    def add_node(kind, key, display=None, **properties):
        node_id = _node_id(kind, key)
        clean = {key_name: _scalar(value, node_id) for key_name, value in properties.items() if value is not None}
        if node_id not in nodes:
            nodes[node_id] = GraphNode(id=node_id, kind=kind, name=display or key, properties=clean)
        return node_id

    def add_edge(kind, source, target, event_id, **properties):
        if source == target:
            return
        edge_id = f"{kind}:{source}:{target}:{event_id}"
        clean = {key: _scalar(value, edge_id) for key, value in properties.items() if value is not None}
        edges.append(GraphEdge(id=edge_id, kind=kind, source=source, target=target, properties=clean))

    artifact_ids = set()
    for artifact in artifacts:
        artifact_id = _attr(artifact, "id")
        where = f"Artifact {artifact_id or '?'}"
        _require_label(artifact, where)
        artifact_id = _text(artifact_id, where, "id")
        artifact_ids.add(artifact_id)
        title = _text(_attr(artifact, "title"), where, "title")
        properties = {}
        for key in ("state", "lifecycle"):
            value = _attr(artifact, key)
            if value is not None:
                properties[key] = _text(value, where, key) if isinstance(value, str) else _scalar(value, where)
        for key in ("stalled", "wont_do", "done"):
            value = _attr(artifact, key)
            if value is not None:
                if not isinstance(value, bool):
                    raise GraphValueUnexportable(f"{where} field {key} must be a boolean.")
                properties[key] = value
        add_node("artifact", artifact_id, title, **properties, title=title)

    for artifact in artifacts:
        artifact_id = _attr(artifact, "id")
        artifact_node = _node_id("artifact", artifact_id)
        events = _attr(artifact, "events")
        where = f"Artifact {artifact_id}"
        if not isinstance(events, (list, tuple)) or not events:
            raise GraphRecordIncomplete(f"{where} needs at least one event.")
        for event in events:
            event_id = _attr(event, "id")
            event_where = f"Event {event_id or '?'} on {artifact_id}"
            _require_label(event, event_where)
            event_id = _text(event_id, event_where, "id")
            if event_id in seen_events:
                raise DuplicateGraphEvent(f"{event_where} repeats event id {event_id}.")
            seen_events.add(event_id)
            event_type = _text(_attr(event, "type"), event_where, "type")
            team_name = _text(_attr(event, "team"), event_where, "team")
            actor_name = _text(_attr(event, "actor"), event_where, "actor")
            at = _day(_attr(event, "at"), event_where)
            detail = _detail(event)
            actor = add_node("person", actor_name)
            team = add_node("team", team_name)
            for person_name, person_team in _memberships(event):
                person = add_node("person", person_name)
                team_node = add_node("team", _text(person_team, event_where, "team"))
                membership.setdefault((person, team_node), []).append(event_id)
            if event_type == "collaborator_join":
                add_edge(
                    "joined", actor, artifact_node, event_id, at=at,
                    source_event=_text_attr(event, "source_event"),
                    is_new_team=_flag(event, "is_new_team"),
                    is_new_collaborator=_flag(event, "is_new_collaborator"),
                    role=detail.get("role") if isinstance(detail.get("role"), str) else None,
                )
                continue
            track = _attr(event, "track")
            add_edge(
                "acted_on", actor, artifact_node, event_id, at=at, event_type=event_type,
                track=track if isinstance(track, str) and track else None,
            )
            if event_type == "owner_assigned":
                owner = add_node("person", detail["owner"])
                add_edge("owns", owner, artifact_node, event_id, at=at)
                add_edge("assigned", actor, owner, event_id, at=at)
            elif event_type == "handoff":
                function_name = detail.get("function")
                if not isinstance(function_name, str) or not function_name.strip():
                    raise GraphRecordIncomplete(f"{event_where} is missing function.")
                function = add_node("function", function_name)
                add_edge("handed_to", artifact_node, function, event_id, at=at)
                add_edge("carried_by", function, team, event_id, at=at)
            elif event_type == "mention":
                mentioned = add_node("person", detail["mentioned"])
                add_edge("mentioned", actor, mentioned, event_id, at=at)
            elif event_type == "watcher_added":
                watcher_name = detail.get("watcher") or actor_name
                watcher = add_node("person", watcher_name)
                add_edge("watches", watcher, artifact_node, event_id, at=at)
            elif event_type == "link_added":
                link = detail.get("link")
                if not isinstance(link, str) or not link.strip():
                    raise GraphRecordIncomplete(f"{event_where} is missing link.")
                pending_links.append((artifact_id, link, event_id, at))

    for source_artifact, link, event_id, at in pending_links:
        if link in artifact_ids:
            add_edge("links", _node_id("artifact", source_artifact), _node_id("artifact", link), event_id, at=at)

    for (person, team), event_ids in membership.items():
        ordered = tuple(sorted(set(event_ids)))
        add_edge("member_of", person, team, "membership", weight=len(ordered), event_ids=",".join(ordered))

    ordered_nodes = tuple(sorted(nodes.values(), key=lambda item: (item.kind, item.id)))
    ordered_edges = tuple(sorted(edges, key=lambda item: (item.kind, item.source, item.target, item.id)))
    known = {item.id for item in ordered_nodes}
    for edge in ordered_edges:
        if edge.source not in known or edge.target not in known:
            raise GraphRecordIncomplete(f"{edge.id} points at a missing node.")
    return LessonGraph(nodes=ordered_nodes, edges=ordered_edges)


def _cypher_literal(value):
    value = _scalar(value, "Cypher value")
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


def _cypher_set(variable, properties):
    ordered = {"example": True, "data_label": EXAMPLE_LABEL}
    ordered.update(properties)
    parts = [f"{variable}.{key} = {_cypher_literal(value)}" for key, value in ordered.items()]
    return "SET " + ", ".join(parts)


def to_cypher(graph):
    """Return a Cypher script. It is text for a person to read, not a connection."""
    if not graph.nodes:
        raise EmptyLessonGraph("There is no lesson graph to export.")
    lines = list(graph.cypher_intro or DEFAULT_CYPHER_INTRO)
    for node in graph.nodes:
        label = _CYPHER_LABEL[node.kind]
        props = {"name": node.name, "kind": node.kind}
        props.update(node.properties)
        lines.append(f"MERGE (n:{label} {{id: {_cypher_literal(node.id)}}})")
        lines.append(_cypher_set("n", props) + ";")
        lines.append("")
    lines.append("// Relationships")
    lines.append("")
    for edge in graph.edges:
        rel = _CYPHER_REL[edge.kind]
        lines.append(f"MATCH (a {{id: {_cypher_literal(edge.source)}}}), (b {{id: {_cypher_literal(edge.target)}}})")
        lines.append(f"MERGE (a)-[r:{rel} {{id: {_cypher_literal(edge.id)}}}]->(b)")
        props = {"kind": edge.kind}
        props.update(edge.properties)
        lines.append(_cypher_set("r", props) + ";")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _graphml_text(value):
    value = _scalar(value, "GraphML value")
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def to_graphml(graph):
    """Return a GraphML document. It is a file, not a live graph."""
    if not graph.nodes:
        raise EmptyLessonGraph("There is no lesson graph to export.")
    ET.register_namespace("", GRAPHML_NS)
    ET.register_namespace("xsi", XSI_NS)
    root = ET.Element(f"{{{GRAPHML_NS}}}graphml")
    root.set(f"{{{XSI_NS}}}schemaLocation", f"{GRAPHML_NS} {GRAPHML_NS}/1.0/graphml.xsd")
    keys = [
        ("kind", "node", "string"),
        ("name", "node", "string"),
        ("title", "node", "string"),
        ("state", "node", "string"),
        ("lifecycle", "node", "string"),
        ("stalled", "node", "boolean"),
        ("wont_do", "node", "boolean"),
        ("done", "node", "boolean"),
        ("example", "all", "boolean"),
        ("data_label", "all", "string"),
        ("edge_kind", "edge", "string"),
        ("at", "edge", "string"),
        ("event_type", "edge", "string"),
        ("track", "edge", "string"),
        ("weight", "edge", "long"),
        ("event_ids", "edge", "string"),
        ("source_event", "edge", "string"),
        ("role", "edge", "string"),
        ("is_new_team", "edge", "boolean"),
        ("is_new_collaborator", "edge", "boolean"),
        ("firmware", "node", "string"),
        ("region", "node", "string"),
        ("release", "node", "string"),
        ("gpu_type", "node", "string"),
        ("customer_id", "node", "string"),
        ("customer_name", "node", "string"),
        ("opened_at", "node", "string"),
        ("declared_at", "node", "string"),
        ("status", "node", "string"),
        ("linked", "node", "boolean"),
        ("signature_complete", "node", "boolean"),
        ("missed_early_signal", "node", "boolean"),
    ]
    for key_id, target, attr_type in keys:
        element = ET.SubElement(root, f"{{{GRAPHML_NS}}}key")
        element.set("id", key_id)
        element.set("for", target)
        element.set("attr.name", key_id)
        element.set("attr.type", attr_type)
    graph_el = ET.SubElement(root, f"{{{GRAPHML_NS}}}graph")
    graph_el.set("id", graph.graph_id)
    graph_el.set("edgedefault", "directed")
    desc = ET.SubElement(graph_el, f"{{{GRAPHML_NS}}}desc")
    desc.text = graph.export_note
    for node in graph.nodes:
        node_el = ET.SubElement(graph_el, f"{{{GRAPHML_NS}}}node")
        node_el.set("id", node.id)
        values = {"kind": node.kind, "name": node.name, "example": True, "data_label": EXAMPLE_LABEL}
        values.update(node.properties)
        for key, value in values.items():
            data = ET.SubElement(node_el, f"{{{GRAPHML_NS}}}data")
            data.set("key", key)
            data.text = _graphml_text(value)
    for edge in graph.edges:
        edge_el = ET.SubElement(graph_el, f"{{{GRAPHML_NS}}}edge")
        edge_el.set("id", edge.id)
        edge_el.set("source", edge.source)
        edge_el.set("target", edge.target)
        values = {"edge_kind": edge.kind, "example": True, "data_label": EXAMPLE_LABEL}
        values.update(edge.properties)
        for key, value in values.items():
            if key not in {item[0] for item in keys}:
                raise GraphValueUnexportable(f"{edge.id} property {key} is not in the GraphML key list.")
            data = ET.SubElement(edge_el, f"{{{GRAPHML_NS}}}data")
            data.set("key", key)
            data.text = _graphml_text(value)
    body = ET.tostring(root, encoding="unicode")
    return "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n" + body + "\n"


def _simple_undirected(graph):
    nodes = [node.id for node in graph.nodes]
    adjacent = {node_id: set() for node_id in nodes}
    weight = {node_id: {} for node_id in nodes}
    for edge in graph.edges:
        if edge.source == edge.target:
            continue
        if edge.source not in adjacent or edge.target not in adjacent:
            raise GraphRecordIncomplete(f"{edge.id} points at a missing node.")
        adjacent[edge.source].add(edge.target)
        adjacent[edge.target].add(edge.source)
        weight[edge.source][edge.target] = weight[edge.source].get(edge.target, 0) + 1
        weight[edge.target][edge.source] = weight[edge.target].get(edge.source, 0) + 1
    return nodes, adjacent, weight


def _betweenness(nodes, adjacent):
    """Unweighted Brandes on an undirected graph, scaled from 0 to 1."""
    score = {node_id: 0.0 for node_id in nodes}
    for source in nodes:
        stack = []
        predecessors = {node_id: [] for node_id in nodes}
        shortest = {node_id: 0 for node_id in nodes}
        shortest[source] = 1
        distance = {node_id: -1 for node_id in nodes}
        distance[source] = 0
        queue = deque([source])
        while queue:
            current = queue.popleft()
            stack.append(current)
            for neighbor in sorted(adjacent[current]):
                if distance[neighbor] < 0:
                    distance[neighbor] = distance[current] + 1
                    queue.append(neighbor)
                if distance[neighbor] == distance[current] + 1:
                    shortest[neighbor] += shortest[current]
                    predecessors[neighbor].append(current)
        dependency = {node_id: 0.0 for node_id in nodes}
        while stack:
            current = stack.pop()
            for predecessor in predecessors[current]:
                share = shortest[predecessor] / shortest[current]
                dependency[predecessor] += share * (1 + dependency[current])
            if current != source:
                score[current] += dependency[current]
    count = len(nodes)
    if count > 2:
        scale = (count - 1) * (count - 2)
        score = {node_id: value / scale for node_id, value in score.items()}
    else:
        score = {node_id: 0.0 for node_id in nodes}
    return score


def _groups(labels, prefix):
    grouped = {}
    for node_id, label in labels.items():
        grouped.setdefault(label, []).append(node_id)
    ordered = sorted(
        (tuple(sorted(members)) for members in grouped.values()),
        key=lambda members: (-len(members), members),
    )
    return tuple(Community(id=f"{prefix}-{index}", members=members) for index, members in enumerate(ordered, start=1))


def _components(nodes, adjacent):
    remaining = set(nodes)
    labels = {}
    component_index = 0
    for start in sorted(nodes):
        if start not in remaining:
            continue
        component_index += 1
        label = f"component-{component_index}"
        queue = deque([start])
        remaining.remove(start)
        labels[start] = label
        while queue:
            current = queue.popleft()
            for neighbor in sorted(adjacent[current]):
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    labels[neighbor] = label
                    queue.append(neighbor)
    return _groups(labels, "component")


def _communities(nodes, adjacent, steps=None):
    """Label propagation. Node order is sorted, and a tie keeps the smaller label."""
    label = {node_id: node_id for node_id in nodes}
    order = sorted(nodes)
    limit = max(len(nodes), 1) * 4 if steps is None else steps
    for _ in range(limit):
        changed = False
        for node_id in order:
            neighbors = adjacent[node_id]
            if not neighbors:
                continue
            counts = {}
            for neighbor in neighbors:
                current = label[neighbor]
                counts[current] = counts.get(current, 0) + 1
            best = max(counts.values())
            chosen = sorted(item for item, count in counts.items() if count == best)[0]
            if chosen != label[node_id]:
                label[node_id] = chosen
                changed = True
        if not changed:
            return _groups(label, "community")
    raise CommunityDidNotSettle("Label propagation did not settle on this lesson graph.")


def analyze_graph(graph):
    """Degree, betweenness, components, and communities on the undirected simple graph."""
    if not graph.nodes:
        raise EmptyLessonGraph("There is no lesson graph to analyze.")
    nodes, adjacent, weight = _simple_undirected(graph)
    count = len(nodes)
    between = _betweenness(nodes, adjacent)
    rows = []
    for node_id in nodes:
        degree = len(adjacent[node_id])
        weighted = sum(weight[node_id].values())
        centrality = degree / (count - 1) if count > 1 else 0.0
        rows.append(Centrality(
            node_id=node_id,
            degree=degree,
            weighted_degree=weighted,
            degree_centrality=centrality,
            betweenness=between[node_id],
        ))
    rows.sort(key=lambda item: (-item.betweenness, -item.degree, item.node_id))
    return {
        "example": True,
        "label": EXAMPLE_LABEL,
        "centrality": tuple(rows),
        "communities": _communities(nodes, adjacent),
        "components": _components(nodes, adjacent),
    }


def analysis_document(graph, analysis=None):
    analysis = analysis or analyze_graph(graph)
    names = {node.id: node for node in graph.nodes}
    centrality = []
    for row in analysis["centrality"]:
        node = names[row.node_id]
        body = row.as_dict()
        body["kind"] = node.kind
        body["name"] = node.name
        centrality.append(body)
    return {
        "example": True,
        "label": EXAMPLE_LABEL,
        "disclaimer": (
            "Invented people and synthetic dates. Example calculation on an export of lesson events. "
            "Not a live score and not a graph database."
        ),
        "nodes": len(graph.nodes),
        "edges": len(graph.edges),
        "centrality": centrality,
        "communities": [item.as_dict() for item in analysis["communities"]],
        "components": [item.as_dict() for item in analysis["components"]],
    }


def _require_incident_stamp(payload):
    if not isinstance(payload, dict):
        raise IncidentGraphIncomplete("Incident graph input must be an object.")
    if payload.get("stamp") != EXAMPLE_STAMP or payload.get("example") is not True:
        raise IncidentGraphUnlabeled("Example file must be labeled EXAMPLE DATA.")
    disclaimer = payload.get("disclaimer")
    if not isinstance(disclaimer, str) or EXAMPLE_STAMP not in disclaimer:
        raise IncidentGraphUnlabeled("Example disclaimer must include EXAMPLE DATA.")
    customers = payload.get("customers")
    if isinstance(customers, list):
        for customer in customers:
            if not isinstance(customer, dict) or not customer.get("invented"):
                name = "?"
                if isinstance(customer, dict):
                    name = customer.get("name") or customer.get("id") or "?"
                raise IncidentGraphUnlabeled(f"Customer {name} must be marked invented.")


def _shared_component(payload):
    infra = payload.get("shared_infra")
    if not isinstance(infra, dict):
        raise SharedComponentMissing("Example file is missing shared-infra fields.")
    values = {}
    for field_name in SHARED_INFRA_FIELDS:
        value = infra.get(field_name)
        if not isinstance(value, str) or not value.strip():
            raise SharedComponentMissing(
                f"Shared component is missing {field_name}."
            )
        values[field_name] = value.strip()
    return values


def _customer_name(payload, customer_id):
    customers = payload.get("customers") or []
    if not isinstance(customers, list):
        return None
    for customer in customers:
        if isinstance(customer, dict) and customer.get("id") == customer_id:
            name = customer.get("name")
            return name if isinstance(name, str) and name.strip() else None
    return None


def build_incident_graph(payload):
    """Build a graph of tickets, a shared component, and a parent incident.

    Linked tickets with a complete signature cluster on the shared component
    and are children of the incident. An unlinked ticket without captured
    shared-infra fields is kept as a distinct missed early signal.
    """
    _require_incident_stamp(payload)
    incident = payload.get("incident")
    if not isinstance(incident, dict) or not isinstance(incident.get("id"), str) or not incident["id"].strip():
        raise IncidentNodeMissing("Example file is missing the parent incident.")
    incident_id = incident["id"].strip()
    children = incident.get("child_tickets") or []
    if children and not isinstance(children, list):
        raise IncidentGraphIncomplete(f"{incident_id} child_tickets must be a list.")
    child_ids = {item for item in children if isinstance(item, str)}
    infra = _shared_component(payload)
    tickets = payload.get("tickets")
    if not isinstance(tickets, list) or not tickets:
        raise IncidentGraphIncomplete("Example file needs at least one ticket.")

    nodes = {}
    edges = []
    seen = set()

    def add_node(kind, key, display=None, **properties):
        node_id = _node_id(kind, key)
        clean = {name: _scalar(value, node_id) for name, value in properties.items() if value is not None}
        if node_id not in nodes:
            nodes[node_id] = GraphNode(id=node_id, kind=kind, name=display or key, properties=clean)
        return node_id

    def add_edge(kind, source, target, edge_key, **properties):
        if source == target:
            return
        edge_id = f"{kind}:{source}:{target}:{edge_key}"
        clean = {name: _scalar(value, edge_id) for name, value in properties.items() if value is not None}
        edges.append(GraphEdge(id=edge_id, kind=kind, source=source, target=target, properties=clean))

    component_key = " / ".join(infra[field_name] for field_name in SHARED_INFRA_FIELDS)
    component = add_node("component", "shared-infra", component_key, **infra)
    parent = add_node(
        "incident",
        incident_id,
        incident_id,
        declared_at=incident.get("declared_at") if isinstance(incident.get("declared_at"), str) else None,
        status=incident.get("status") if isinstance(incident.get("status"), str) else None,
    )
    add_edge("evidenced_in", component, parent, incident_id)

    for ticket in tickets:
        if not isinstance(ticket, dict):
            raise IncidentGraphIncomplete("Every ticket must be an object.")
        ticket_id = ticket.get("id")
        if not isinstance(ticket_id, str) or not ticket_id.strip():
            raise IncidentGraphIncomplete("A ticket is missing an id.")
        ticket_id = ticket_id.strip()
        if ticket_id in seen:
            raise IncidentGraphIncomplete(f"Ticket {ticket_id} is repeated.")
        seen.add(ticket_id)
        linked = ticket.get("linked_incident") == incident_id or ticket_id in child_ids
        signature_complete = ticket.get("signature_complete") is True
        missed = (not linked) and (ticket.get("signature_complete") is False)
        customer_id = ticket.get("customer_id") if isinstance(ticket.get("customer_id"), str) else None
        add_node(
            "ticket",
            ticket_id,
            ticket_id,
            customer_id=customer_id,
            customer_name=_customer_name(payload, customer_id),
            opened_at=ticket.get("opened_at") if isinstance(ticket.get("opened_at"), str) else None,
            linked=linked,
            signature_complete=signature_complete,
            missed_early_signal=missed,
        )
        ticket_node = _node_id("ticket", ticket_id)
        if signature_complete:
            add_edge("shares_component", ticket_node, component, ticket_id)
        if linked:
            add_edge("child_of", ticket_node, parent, ticket_id)

    ordered_nodes = tuple(sorted(nodes.values(), key=lambda item: (item.kind, item.id)))
    ordered_edges = tuple(sorted(edges, key=lambda item: (item.kind, item.source, item.target, item.id)))
    known = {item.id for item in ordered_nodes}
    for edge in ordered_edges:
        if edge.source not in known or edge.target not in known:
            raise IncidentGraphIncomplete(f"{edge.id} points at a missing node.")
    return LessonGraph(
        nodes=ordered_nodes,
        edges=ordered_edges,
        graph_id="incident-graph",
        export_note=(
            "EXAMPLE DATA. Invented customers and synthetic tickets. "
            "Export of the example incident graph. Not a live graph."
        ),
        cypher_intro=INCIDENT_CYPHER_INTRO,
    )


def incident_graph_from_example(path=None):
    """Load the labeled escalation-to-incident example and build its graph."""
    source = Path(path or INCIDENT_EXAMPLE)
    if not source.is_file():
        raise IncidentGraphIncomplete(f"Example escalation-to-incident file not found: {source}")
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise IncidentGraphIncomplete(f"Example file is not valid JSON: {source}") from exc
    return build_incident_graph(payload)


def write_incident_graph(graph, out_dir):
    """Write the incident graph as Cypher, GraphML, and a short analysis JSON."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "incident-graph.cypher": to_cypher(graph),
        "incident-graph.graphml": to_graphml(graph),
        "incident-graph.analysis.json": json.dumps(analysis_document(graph), indent=2) + "\n",
    }
    written = []
    for name, body in files.items():
        path = out_dir / name
        path.write_text(body, encoding="utf-8")
        written.append(path)
    return written


def graph_from_example(path=None):
    """Load the labeled example event file and build its graph."""
    from lesson_events import load_attention
    return build_lesson_graph(load_attention(path))


def write_graph(graph, out_dir):
    """Write the Cypher script, the GraphML file, and the analysis JSON."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "lesson-graph.cypher": to_cypher(graph),
        "lesson-graph.graphml": to_graphml(graph),
        "lesson-graph.analysis.json": json.dumps(analysis_document(graph), indent=2) + "\n",
    }
    written = []
    for name, text in files.items():
        path = out_dir / name
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description="Export the example lesson graph as Cypher and GraphML.")
    parser.add_argument("--data", type=Path, default=None, help="Labeled example event file.")
    parser.add_argument("--out", type=Path, required=True, help="Directory for the export files.")
    args = parser.parse_args(argv)
    try:
        written = write_graph(graph_from_example(args.data), args.out)
    except LessonGraphFailure as exc:
        print(f"error: {exc.failure_class}: {exc}", file=sys.stderr)
        return 1
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
