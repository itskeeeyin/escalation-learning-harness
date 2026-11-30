"""Generate the example incident-graph PNG.

Reads examples/escalation-to-incident.example.json through
lesson_graph.incident_graph_from_example and writes a stamped figure:
related tickets cluster on a shared component node and link to the
parent incident; the unlinked missed early ticket sits apart. Every
chart is stamped EXAMPLE DATA.

The page is light (#f6f7fb) and the type is Inter. Boxes use blue, purple,
green, and orange.

    python3 scripts/make_incident_graph_chart.py
    python3 scripts/make_incident_graph_chart.py \
        --data examples/escalation-to-incident.example.json --out docs/images
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lesson_graph import incident_graph_from_example

DEFAULT_DATA = ROOT / "examples" / "escalation-to-incident.example.json"
DEFAULT_OUT = ROOT / "docs" / "images"
CHART = "escalation-to-incident-graph.png"

PAGE = "#f6f7fb"
PANEL = "#ffffff"
INK = "#1b2433"
MUTED = "#5c677d"
LINE = "#d9deea"
BLUE = "#2f6fed"
PURPLE = "#7a4de0"
GREEN = "#1f9a62"
ORANGE = "#e06a12"
SOFT_BLUE = "#e8eefc"
SOFT_PURPLE = "#eee8fb"
SOFT_GREEN = "#e6f5ee"
SOFT_ORANGE = "#fceee3"
STAMP = "EXAMPLE DATA"
STAMP_NOTE = "EXAMPLE DATA — illustrative only, not a live score"


class IncidentGraphChartFailure(Exception):
    """Base class. ``failure_class`` is the class name."""

    def __init__(self, message):
        self.failure_class = type(self).__name__
        super().__init__(message)


class IncidentGraphChartFontMissing(IncidentGraphChartFailure):
    pass


class IncidentGraphChartDependencyMissing(IncidentGraphChartFailure):
    pass


def _font_dirs(directories):
    if directories is not None:
        return tuple(Path(path) for path in directories)
    return (
        Path(__file__).resolve().parent / "fonts",
        Path.home() / ".local" / "share" / "fonts",
        Path("/usr/share/fonts"),
    )


def register_inter(directories=None):
    """Register Inter Regular and SemiBold. Fail by name when Regular is absent."""
    from matplotlib import font_manager

    found = {}
    for directory in _font_dirs(directories):
        if not directory.is_dir():
            continue
        for name in (
            "Inter-Regular.ttf",
            "Inter-Medium.ttf",
            "Inter-SemiBold.ttf",
            "Inter-Bold.ttf",
        ):
            if name in found:
                continue
            matches = sorted(directory.rglob(name))
            if matches:
                found[name] = matches[0]
    regular = found.get("Inter-Regular.ttf")
    if regular is None:
        raise IncidentGraphChartFontMissing(
            "Inter Regular is missing. Incident-graph charts use Inter on a light page. "
            "Install Inter, or place Inter-Regular.ttf under ~/.local/share/fonts."
        )
    for name in (
        "Inter-Regular.ttf",
        "Inter-Medium.ttf",
        "Inter-SemiBold.ttf",
        "Inter-Bold.ttf",
    ):
        extra = found.get(name)
        if extra is not None:
            font_manager.fontManager.addfont(str(extra))
    return regular


def require_plotting():
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
    except ImportError as exc:
        raise IncidentGraphChartDependencyMissing(
            "matplotlib is required to generate the incident-graph chart. "
            "Install it with python3 -m pip install -r requirements-dev.txt."
        ) from exc
    return matplotlib, plt, FancyBboxPatch, FancyArrowPatch


def _apply_style(plt):
    plt.rcParams.update({
        "font.family": "Inter",
        "font.size": 11,
        "text.color": INK,
        "figure.facecolor": PAGE,
        "savefig.facecolor": PAGE,
        "savefig.dpi": 180,
    })


def rounded(ax, FancyBboxPatch, x, y, w, h, facecolor=PANEL, edgecolor=LINE, lw=1.2, radius=0.4, z=2, linestyle="-"):
    patch = FancyBboxPatch(
        (x, y), w, h,
        boxstyle=f"round,pad=0,rounding_size={radius}",
        facecolor=facecolor, edgecolor=edgecolor, linewidth=lw,
        linestyle=linestyle, zorder=z, clip_on=False,
    )
    ax.add_patch(patch)
    return patch


def text(ax, x, y, s, **kwargs):
    kwargs.setdefault("color", INK)
    kwargs.setdefault("ha", "left")
    kwargs.setdefault("va", "center")
    kwargs.setdefault("zorder", 4)
    return ax.text(x, y, s, **kwargs)


def footer(fig, series):
    fig.text(0.985, 0.975, STAMP, ha="right", va="top", fontsize=13, color=ORANGE, fontweight="semibold")
    fig.text(0.985, 0.016, STAMP_NOTE, ha="right", va="bottom", fontsize=9, color=ORANGE, fontweight="semibold")
    fig.text(0.02, 0.016, f"escalation-learning-harness · {series}", ha="left", va="bottom", fontsize=9, color=MUTED)


def arrow(ax, FancyArrowPatch, x1, y1, x2, y2, color, lw=1.6):
    patch = FancyArrowPatch(
        (x1, y1), (x2, y2),
        arrowstyle="-|>", mutation_scale=13, linewidth=lw,
        color=color, zorder=3, shrinkA=0, shrinkB=0, clip_on=False,
    )
    ax.add_patch(patch)
    return patch


def _center(box):
    x, y, w, h = box
    return x + w / 2, y + h / 2


def _anchor(box, toward):
    """A point on the box edge facing another box center."""
    cx, cy = _center(box)
    tx, ty = _center(toward)
    x, y, w, h = box
    dx, dy = tx - cx, ty - cy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return cx, cy
    # Intersect with the rectangle edge
    hx, hy = w / 2, h / 2
    scale = min(
        hx / abs(dx) if abs(dx) > 1e-6 else 1e9,
        hy / abs(dy) if abs(dy) > 1e-6 else 1e9,
    )
    return cx + dx * scale, cy + dy * scale


def make_incident_graph(graph, plt, FancyBboxPatch, FancyArrowPatch):
    fig, ax = plt.subplots(figsize=(16.2, 10.6))
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    ax.set_xlim(0, 162)
    ax.set_ylim(0, 106)
    ax.axis("off")
    ax.set_facecolor(PAGE)
    fig.patch.set_facecolor(PAGE)

    text(ax, 3.2, 101.4, "Related tickets cluster on shared infrastructure", fontsize=22, fontweight="bold")
    text(
        ax, 3.2, 96.6,
        "Example GPU cloud case EX-E2I-1. Invented customers: Helio Labs, QuantaForge, and Rivermark Bio.\n"
        "Linked tickets share one component node and are children of INC-441. This is not a live graph.",
        fontsize=11, color=MUTED, va="top", linespacing=1.35,
    )
    footer(fig, "escalation to incident")

    # Missed early signal zone
    rounded(ax, FancyBboxPatch, 3.0, 18.0, 38.4, 68.0, facecolor=SOFT_ORANGE, edgecolor=ORANGE, lw=1.5, radius=0.55, linestyle=(0, (3.2, 2.4)))
    text(ax, 22.2, 81.6, "Missed early signal", ha="center", fontsize=12, color=ORANGE, fontweight="semibold")
    text(
        ax, 22.2, 77.6,
        "Not linked to the parent incident",
        ha="center", fontsize=9.2, color=ORANGE,
    )

    missed = (8.0, 42.0, 28.4, 28.0)
    rounded(ax, FancyBboxPatch, *missed, facecolor=PANEL, edgecolor=ORANGE, lw=1.8, radius=0.45, linestyle=(0, (3.2, 2.4)), z=3)
    text(ax, 22.2, 64.4, "TCK-18390", ha="center", fontsize=13, color=ORANGE, fontweight="semibold")
    text(ax, 22.2, 59.8, "Helio Labs", ha="center", fontsize=10.4, fontweight="semibold")
    text(
        ax, 22.2, 53.0,
        "Opened 15 Nov 19:40\nClosed as isolated\nShared-infra fields\nwere not captured",
        ha="center", fontsize=9.2, color=MUTED, linespacing=1.35, va="center",
    )
    text(
        ax, 22.2, 28.0,
        "Stays off the cluster.\nThe retro names this\nas a missed early signal.",
        ha="center", fontsize=9.4, color=MUTED, va="top", linespacing=1.35,
    )

    # Parent incident
    incident = (82.0, 72.0, 62.0, 16.4)
    rounded(ax, FancyBboxPatch, *incident, facecolor=SOFT_PURPLE, edgecolor=PURPLE, lw=1.8, radius=0.5, z=3)
    text(ax, 113.0, 84.4, "Parent incident", ha="center", fontsize=9.2, color=PURPLE, fontweight="semibold")
    text(ax, 113.0, 80.0, "INC-441", ha="center", fontsize=16, color=PURPLE, fontweight="bold")
    text(ax, 113.0, 75.8, "Declared 16 Nov 16:35", ha="center", fontsize=9.6, color=MUTED)

    # Shared component
    component = (82.0, 40.6, 62.0, 22.8)
    rounded(ax, FancyBboxPatch, *component, facecolor=SOFT_BLUE, edgecolor=BLUE, lw=1.8, radius=0.5, z=3)
    text(ax, 113.0, 60.2, "Shared component", ha="center", fontsize=9.2, color=BLUE, fontweight="semibold")
    text(ax, 113.0, 55.8, "Firmware, region, release, GPU type", ha="center", fontsize=10.2, fontweight="semibold")
    text(
        ax, 111.0, 49.0,
        "nic-fw-4.2.7    ·    us-west-a\ncluster-image-2026.11.12    ·    gpu-type-80g",
        ha="center", fontsize=9.4, color=MUTED, va="center", linespacing=1.4,
    )

    tickets = [
        (47.6, 16.4, 31.2, 16.8, "TCK-18421", "Helio Labs", "First report  08:14"),
        (86.8, 16.4, 31.2, 16.8, "TCK-18467", "QuantaForge", "Same signature  15:22"),
        (126.0, 16.4, 31.2, 16.8, "TCK-18502", "Rivermark Bio", "After declaration  18:02"),
    ]
    ticket_boxes = []
    for x, y, w, h, title, customer, blurb in tickets:
        box = (x, y, w, h)
        ticket_boxes.append(box)
        rounded(ax, FancyBboxPatch, *box, facecolor=SOFT_GREEN, edgecolor=GREEN, lw=1.7, radius=0.45, z=3)
        text(ax, x + w / 2, y + h - 3.15, title, ha="center", fontsize=12, color=GREEN, fontweight="semibold")
        text(ax, x + w / 2, y + h - 6.85, customer, ha="center", fontsize=9.6, fontweight="semibold")
        text(ax, x + w / 2, y + 6.15, blurb, ha="center", fontsize=8.5, color=MUTED)
        text(ax, x + w / 2, y + 3.0, "Child of INC-441", ha="center", fontsize=8.4, color=PURPLE, fontweight="semibold")

    # Tickets cluster on the component. The component is evidenced in the
    # parent incident. Each linked ticket is also labeled as a child of INC-441.
    a = _anchor(component, incident)
    b = _anchor(incident, component)
    arrow(ax, FancyArrowPatch, a[0], a[1], b[0], b[1], PURPLE, lw=1.8)
    text(ax, 116.6, 67.6, "EVIDENCED_IN", ha="left", fontsize=8.4, color=PURPLE, fontweight="semibold")

    for box in ticket_boxes:
        start_pt = _anchor(box, component)
        end_pt = _anchor(component, box)
        arrow(ax, FancyArrowPatch, start_pt[0], start_pt[1], end_pt[0], end_pt[1], BLUE, lw=1.6)
    text(ax, 113.0, 37.4, "SHARES_COMPONENT", ha="center", fontsize=8.4, color=BLUE, fontweight="semibold")

    # Legend
    rounded(ax, FancyBboxPatch, 3.0, 4.6, 154.0, 9.2, facecolor=PANEL, edgecolor=LINE, lw=1.0, radius=0.4, z=2)
    legend = (
        (GREEN, "Linked ticket"),
        (BLUE, "Shared component"),
        (PURPLE, "Parent incident"),
        (ORANGE, "Unlinked missed ticket"),
    )
    x = 10.0
    for color, label in legend:
        rounded(ax, FancyBboxPatch, x, 7.2, 3.2, 3.2, facecolor=color, edgecolor=color, radius=0.25, z=3)
        text(ax, x + 4.4, 8.8, label, fontsize=10, va="center")
        x += 38.0

    # The unused `graph` argument keeps the renderer honest: fail if the example
    # graph no longer matches the figure we drew.
    by_id = {node.id: node for node in graph.nodes}
    if "ticket:TCK-18390" not in by_id or not by_id["ticket:TCK-18390"].properties.get("missed_early_signal"):
        raise IncidentGraphChartFailure("The chart needs the missed early ticket TCK-18390 on the graph.")
    if "incident:INC-441" not in by_id:
        raise IncidentGraphChartFailure("The chart needs parent incident INC-441 on the graph.")
    return fig


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate the example incident-graph PNG.")
    parser.add_argument("--data", default=str(DEFAULT_DATA), help="Path to the example JSON.")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output directory.")
    args = parser.parse_args(argv)
    try:
        graph = incident_graph_from_example(args.data)
        register_inter()
        matplotlib, plt, FancyBboxPatch, FancyArrowPatch = require_plotting()
        _apply_style(plt)
        fig = make_incident_graph(graph, plt, FancyBboxPatch, FancyArrowPatch)
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / CHART
        fig.savefig(path, dpi=180)
        plt.close(fig)
        print(path)
        return 0
    except Exception as exc:
        failure = getattr(exc, "failure_class", type(exc).__name__)
        print(f"error: {failure}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
