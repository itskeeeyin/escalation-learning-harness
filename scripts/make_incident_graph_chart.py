"""Generate the example incident-graph figure with open-diagram.

Reads examples/escalation-to-incident.example.json through
lesson_graph.incident_graph_from_example and writes a stamped figure:
related tickets cluster on a shared component node and link to the
parent incident; the unlinked missed early ticket sits apart. Every
chart is stamped EXAMPLE DATA.

The page is light (#f6f7fb) and the type is Inter (bundled with
open-diagram). Boxes use blue, purple, green, and orange.

PNG export uses cairosvg, not Chrome (ChromeHeadlessDidNotFinish).

    python3 scripts/make_incident_graph_chart.py
    python3 scripts/make_incident_graph_chart.py \
        --data examples/escalation-to-incident.example.json --out docs/images
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from diagram_render import (
    BLUE,
    GREEN,
    ORANGE,
    PAGE,
    PURPLE,
    SOFT_BLUE,
    SOFT_GREEN,
    SOFT_ORANGE,
    SOFT_PURPLE,
    STAMP,
    require_open_diagram,
    runbook_theme,
    save_diagram,
)
from lesson_graph import incident_graph_from_example

DEFAULT_DATA = ROOT / "examples" / "escalation-to-incident.example.json"
DEFAULT_OUT = ROOT / "docs" / "images"
CHART = "escalation-to-incident-graph.png"

TICKET_W = 226
CLUSTER_W = TICKET_W * 3 + 40 * 2


class IncidentGraphChartFailure(Exception):
    """Base class. ``failure_class`` is the class name."""

    def __init__(self, message):
        self.failure_class = type(self).__name__
        super().__init__(message)


class IncidentGraphChartDependencyMissing(IncidentGraphChartFailure):
    pass


def _theme():
    _, _, _, _, _, Status, _, _ = require_open_diagram()
    return runbook_theme(
        statuses={
            "linked": Status("Linked ticket", stroke=GREEN, fill=SOFT_GREEN),
            "component": Status("Shared component", stroke=BLUE, fill=SOFT_BLUE),
            "incident": Status("Parent incident", stroke=PURPLE, fill=SOFT_PURPLE),
            "missed": Status(
                "Unlinked missed ticket",
                stroke=ORANGE,
                fill=SOFT_ORANGE,
                dash="dashed",
            ),
        },
        link_labels={
            "shares": "SHARES_COMPONENT",
            "evidence": "EVIDENCED_IN",
            "child": "CHILD_OF",
        },
    )


def _require_graph(graph):
    by_id = {node.id: node for node in graph.nodes}
    if "ticket:TCK-18390" not in by_id or not by_id["ticket:TCK-18390"].properties.get(
        "missed_early_signal"
    ):
        raise IncidentGraphChartFailure(
            "The chart needs the missed early ticket TCK-18390 on the graph."
        )
    if "incident:INC-441" not in by_id:
        raise IncidentGraphChartFailure(
            "The chart needs parent incident INC-441 on the graph."
        )


def make_incident_graph(graph):
    """Build the incident-graph diagram. ``graph`` must include TCK-18390 and INC-441."""
    _require_graph(graph)
    _, Card, Diagram, _, Panel, _, _, Tiles = require_open_diagram()
    d = Diagram(
        "Related tickets cluster on shared infrastructure",
        subtitle=(
            "Example GPU cloud case EX-E2I-1. Invented customers: Helio Labs, "
            "QuantaForge, and Rivermark Bio. Linked tickets share one component "
            "node and are children of INC-441. This is not a live graph."
        ),
        tag=STAMP,
        theme=_theme(),
        routing="orthogonal",
    )
    missed = Panel(
        "TCK-18390",
        Tiles(
            [
                "Opened 15 Nov 19:40",
                "Closed as isolated",
                "Shared-infra fields were not captured",
            ],
            cols=1,
        ),
        sub="Helio Labs",
        footer="Not linked to INC-441",
        status="missed",
        tone="orange",
        width=250,
        name="tck-18390",
    )
    incident = Panel(
        "INC-441",
        Tiles(["Declared 16 Nov 16:35"], cols=1),
        sub="Parent incident",
        status="incident",
        tone="purple",
        width=CLUSTER_W,
        name="inc-441",
    )
    component = Panel(
        "Firmware, region, release, GPU type",
        Card(
            "Shared values",
            [
                ("Firmware", "nic-fw-4.2.7"),
                ("Region", "us-west-a"),
                ("Release", "cluster-image-2026.11.12"),
                ("GPU type", "gpu-type-80g"),
            ],
        ),
        status="component",
        tone="blue",
        width=CLUSTER_W,
        name="component",
    )
    ticket_18421 = Panel(
        "TCK-18421",
        Tiles(["First report  08:14", "Child of INC-441"], cols=1),
        sub="Helio Labs",
        status="linked",
        tone="green",
        width=TICKET_W,
        name="tck-18421",
    )
    ticket_18467 = Panel(
        "TCK-18467",
        Tiles(["Same signature  15:22", "Child of INC-441"], cols=1),
        sub="QuantaForge",
        status="linked",
        tone="green",
        width=TICKET_W,
        name="tck-18467",
    )
    ticket_18502 = Panel(
        "TCK-18502",
        Tiles(["After declaration  18:02", "Child of INC-441"], cols=1),
        sub="Rivermark Bio",
        status="linked",
        tone="green",
        width=TICKET_W,
        name="tck-18502",
    )
    missed_p = d.add(missed, 0, 8)
    incident_p = d.right_of(missed_p, incident, gap=140, align="top", width=CLUSTER_W)
    component_p = d.below(incident_p, component, gap=52, align="center", width=CLUSTER_W)
    t21 = d.below(component_p, ticket_18421, gap=52, align="left", width=TICKET_W)
    t67 = d.right_of(t21, ticket_18467, gap=40, align="top", width=TICKET_W)
    t02 = d.right_of(t67, ticket_18502, gap=40, align="top", width=TICKET_W)
    d.enclosure(
        "Missed early signal",
        [missed_p],
        sub="Stays off the cluster. The retro names this as a missed early signal.",
        border="dashed",
        fill=SOFT_ORANGE,
        stroke=ORANGE,
        pad=28,
    )
    # CHILD_OF is a caption on each linked ticket, same as the previous figure,
    # so arrows do not cross the component box. All open-diagram links share
    # one theme.line color.
    d.link(t21, component_p, kind="shares", label="SHARES_COMPONENT", start="top", end="bottom")
    d.link(t67, component_p, kind="shares", label="SHARES_COMPONENT", start="top", end="bottom")
    d.link(t02, component_p, kind="shares", label="SHARES_COMPONENT", start="top", end="bottom")
    d.link(component_p, incident_p, kind="evidence", label="EVIDENCED_IN", start="top", end="bottom")
    return d


def write_chart(graph, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / CHART
    save_diagram(make_incident_graph(graph), path, png=True)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate the example incident-graph PNG.")
    parser.add_argument("--data", default=str(DEFAULT_DATA), help="Path to the example JSON.")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output directory.")
    args = parser.parse_args(argv)
    try:
        graph = incident_graph_from_example(args.data)
        path = write_chart(graph, args.out)
        print(path)
        return 0
    except Exception as exc:
        failure = getattr(exc, "failure_class", type(exc).__name__)
        print(f"error: {failure}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
