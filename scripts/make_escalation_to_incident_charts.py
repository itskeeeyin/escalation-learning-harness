"""Generate the example escalation-to-incident overview PNGs.

Reads examples/escalation-to-incident.example.json and writes two stamped
figures: a swimlane timeline of the escalation and incident lanes, and a
weekly tickets-to-escalations-to-incidents funnel. Every chart is stamped
EXAMPLE DATA.

The page is light (#f6f7fb) and the type is Inter. Boxes use blue, purple,
green, and orange.

    python3 scripts/make_escalation_to_incident_charts.py
    python3 scripts/make_escalation_to_incident_charts.py \
        --data examples/escalation-to-incident.example.json --out docs/images
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "examples" / "escalation-to-incident.example.json"
DEFAULT_OUT = ROOT / "docs" / "images"

CHARTS = (
    "escalation-to-incident-swimlane.png",
    "escalation-to-incident-funnel.png",
)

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

REQUIRED_TOP = (
    "disclaimer",
    "example",
    "stamp",
    "scenario_id",
    "customers",
    "tickets",
    "escalation",
    "incident",
    "roles",
    "handoff_package",
    "phases",
    "timeline",
    "funnel",
    "time_to_detect_pattern",
    "retro",
)


class IncidentChartFailure(Exception):
    """Base class. ``failure_class`` is the class name."""

    def __init__(self, message):
        self.failure_class = type(self).__name__
        super().__init__(message)


class IncidentChartInputInvalid(IncidentChartFailure):
    pass


class IncidentChartFontMissing(IncidentChartFailure):
    pass


class IncidentChartDependencyMissing(IncidentChartFailure):
    pass


def _parse_when(value):
    if not isinstance(value, str) or not value:
        raise IncidentChartInputInvalid("A timeline timestamp is missing.")
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise IncidentChartInputInvalid(f"Not a timestamp: {value}") from exc


def load_example(path=None):
    """Load the stamped example file, or say what is wrong with it."""
    path = Path(path or DEFAULT_DATA)
    if not path.is_file():
        raise IncidentChartInputInvalid(f"Example escalation-to-incident file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise IncidentChartInputInvalid(f"Example file is not valid JSON: {path}") from exc
    if not isinstance(data, dict):
        raise IncidentChartInputInvalid(f"Example file must be an object: {path}")
    missing = [key for key in REQUIRED_TOP if key not in data]
    if missing:
        raise IncidentChartInputInvalid(
            "Example file is missing required fields: " + ", ".join(missing)
        )
    if data.get("stamp") != STAMP or data.get("example") is not True:
        raise IncidentChartInputInvalid("Example file must be labeled EXAMPLE DATA.")
    disclaimer = data.get("disclaimer")
    if not isinstance(disclaimer, str) or STAMP not in disclaimer:
        raise IncidentChartInputInvalid("Example disclaimer must include EXAMPLE DATA.")
    customers = data["customers"]
    if not isinstance(customers, list) or not customers:
        raise IncidentChartInputInvalid("Example file needs invented customers.")
    for customer in customers:
        if not customer.get("invented"):
            raise IncidentChartInputInvalid(
                f"Customer {customer.get('name', customer.get('id'))} must be marked invented."
            )
    funnel = data["funnel"]
    for key in ("tickets", "escalations", "incidents", "escalations_needing_pattern_review"):
        if key not in funnel:
            raise IncidentChartInputInvalid(f"Funnel is missing {key}.")
    tickets, escalations, incidents = (
        funnel["tickets"],
        funnel["escalations"],
        funnel["incidents"],
    )
    review = funnel["escalations_needing_pattern_review"]
    if escalations - incidents != review:
        raise IncidentChartInputInvalid(
            "escalations_needing_pattern_review must equal escalations minus incidents."
        )
    if not tickets > escalations > incidents > 0:
        raise IncidentChartInputInvalid("Funnel counts must descend: tickets > escalations > incidents.")
    metric = data["time_to_detect_pattern"]
    first = _parse_when(metric.get("first_report_at"))
    declared = _parse_when(metric.get("incident_declared_at"))
    if declared <= first:
        raise IncidentChartInputInvalid("Incident declaration must be after the first report.")
    minutes = int((declared - first).total_seconds() // 60)
    if metric.get("minutes") != minutes:
        raise IncidentChartInputInvalid(
            f"time_to_detect_pattern.minutes should be {minutes}, not {metric.get('minutes')}."
        )
    return data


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
        raise IncidentChartFontMissing(
            "Inter Regular is missing. Escalation-to-incident charts use Inter on a light page. "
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
        from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Polygon
    except ImportError as exc:
        raise IncidentChartDependencyMissing(
            "matplotlib is required to generate escalation-to-incident charts. "
            "Install it with python3 -m pip install -r requirements-dev.txt."
        ) from exc
    return matplotlib, plt, FancyBboxPatch, FancyArrowPatch, Polygon


def _apply_style(plt):
    plt.rcParams.update({
        "font.family": "Inter",
        "font.size": 11,
        "text.color": INK,
        "figure.facecolor": PAGE,
        "savefig.facecolor": PAGE,
        "savefig.dpi": 180,
    })


def rounded(ax, FancyBboxPatch, x, y, w, h, facecolor=PANEL, edgecolor=LINE, lw=1.2, radius=0.4, z=2):
    patch = FancyBboxPatch(
        (x, y), w, h,
        boxstyle=f"round,pad=0,rounding_size={radius}",
        facecolor=facecolor, edgecolor=edgecolor, linewidth=lw,
        zorder=z, clip_on=False,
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


def make_swimlane(data, plt, FancyBboxPatch):
    fig, ax = plt.subplots(figsize=(16.2, 11.6))
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    ax.set_xlim(0, 162)
    ax.set_ylim(0, 116)
    ax.axis("off")
    ax.set_facecolor(PAGE)
    fig.patch.set_facecolor(PAGE)

    metric = data["time_to_detect_pattern"]
    text(ax, 3.2, 110.8, "From a single escalation to a multi-customer incident", fontsize=22, fontweight="bold")
    text(
        ax, 3.2, 106.4,
        "Example GPU cloud case EX-E2I-1. Invented customers: Helio Labs, QuantaForge, and Rivermark Bio.\n"
        "Two lanes, with the handoff at incident declaration. This is not a live score.",
        fontsize=11, color=MUTED, va="top", linespacing=1.35,
    )
    footer(fig, "escalation to incident")

    rounded(ax, FancyBboxPatch, 112.4, 103.6, 46.4, 7.6, facecolor=SOFT_ORANGE, edgecolor=ORANGE, lw=1.4, radius=0.45)
    text(ax, 135.6, 108.2, "Time to detect pattern", ha="center", fontsize=9.5, color=ORANGE, fontweight="semibold")
    text(ax, 135.6, 105.4, f"{metric['label']}   ·   first report  →  incident declared", ha="center", fontsize=10.2, fontweight="semibold")

    # Time axis: 16 Nov 08:00–24:00 maps to x=28..156
    x0, x1 = 28.0, 156.0
    axis_y = 96.6

    def x_at(hour, minute=0):
        t = hour + minute / 60.0
        return x0 + (t - 8.0) / 16.0 * (x1 - x0)

    text(ax, 3.2, axis_y + 2.4, "16 Nov 2026", fontsize=10, color=MUTED, fontweight="semibold")
    ax.plot([x0, x1], [axis_y, axis_y], color=LINE, lw=1.4, zorder=3, clip_on=False)
    for hour in range(8, 25, 2):
        x = x_at(hour)
        ax.plot([x, x], [axis_y - 0.7, axis_y + 0.7], color=LINE, lw=1.2, zorder=3, clip_on=False)
        label = "24:00" if hour == 24 else f"{hour:02d}:00"
        text(ax, x, axis_y + 2.3, label, ha="center", fontsize=9, color=MUTED)

    handoff_x = x_at(16, 35)
    first_x = x_at(8, 14)

    # Lane bands
    esc_y, esc_h = 58.6, 32.4
    inc_y, inc_h = 22.8, 32.4
    rounded(ax, FancyBboxPatch, 3.0, esc_y, 155.8, esc_h, facecolor=SOFT_BLUE, edgecolor="#d5def5", lw=1.0, radius=0.55, z=1)
    rounded(ax, FancyBboxPatch, 3.0, inc_y, 155.8, inc_h, facecolor=SOFT_ORANGE, edgecolor="#f3dcc8", lw=1.0, radius=0.55, z=1)

    rounded(ax, FancyBboxPatch, 4.2, esc_y + 22.6, 21.6, 8.0, facecolor=BLUE, edgecolor="none", lw=0, radius=0.45, z=3)
    text(ax, 15.0, esc_y + 27.8, "Escalation", ha="center", fontsize=11, color="white", fontweight="semibold")
    text(ax, 15.0, esc_y + 24.8, "management", ha="center", fontsize=11, color="white", fontweight="semibold")

    rounded(ax, FancyBboxPatch, 4.2, inc_y + 22.6, 21.6, 8.0, facecolor=ORANGE, edgecolor="none", lw=0, radius=0.45, z=3)
    text(ax, 15.0, inc_y + 27.8, "Incident", ha="center", fontsize=11, color="white", fontweight="semibold")
    text(ax, 15.0, inc_y + 24.8, "management", ha="center", fontsize=11, color="white", fontweight="semibold")

    # Handoff band
    band_w = 1.15
    ax.add_patch(
        __import__("matplotlib.patches", fromlist=["Rectangle"]).Rectangle(
            (handoff_x - band_w / 2, inc_y), band_w, (esc_y + esc_h) - inc_y,
            facecolor=PURPLE, edgecolor="none", alpha=0.18, zorder=2, clip_on=False,
        )
    )
    ax.plot([handoff_x, handoff_x], [inc_y, esc_y + esc_h + 0.2], color=PURPLE, lw=1.7, linestyle=(0, (3, 2.5)), zorder=3, clip_on=False)
    pill_w, pill_h = 31.6, 3.6
    rounded(ax, FancyBboxPatch, handoff_x + 1.3, esc_y + esc_h + 0.55, pill_w, pill_h, facecolor=SOFT_PURPLE, edgecolor=PURPLE, lw=1.2, radius=0.35, z=5)
    text(ax, handoff_x + 1.3 + pill_w / 2, esc_y + esc_h + 0.55 + pill_h / 2, "Handoff  ·  16:35  ·  INC-441 declared", ha="center", fontsize=9.4, color=PURPLE, fontweight="semibold", zorder=6)

    # Time-to-detect bracket above the escalation lane, under the axis
    bracket_y = 94.4
    ax.plot([first_x, first_x, handoff_x, handoff_x], [bracket_y - 1.3, bracket_y, bracket_y, bracket_y - 1.3], color=ORANGE, lw=1.5, zorder=3, clip_on=False)
    mid = (first_x + handoff_x) / 2
    text(ax, mid, bracket_y + 1.45, f"{metric['label']}  to detect the pattern", ha="center", fontsize=10, color=ORANGE, fontweight="semibold")

    def card(x, y, w, h, fill, edge, title, body, title_color):
        rounded(ax, FancyBboxPatch, x, y, w, h, facecolor=fill, edgecolor=edge, lw=1.35, radius=0.4, z=3)
        text(ax, x + w / 2, y + h - 2.15, title, ha="center", fontsize=9.4, color=title_color, fontweight="semibold")
        text(ax, x + w / 2, y + h / 2 - 0.85, body, ha="center", va="center", fontsize=8.7, color=INK, linespacing=1.25)

    # Escalation-lane cards (pre and post handoff)
    card(x_at(8, 14) - 8.3, 80.4, 16.6, 8.6, PANEL, BLUE, "08:14  First report", "TCK-18421\nHelio Labs", BLUE)
    card(x_at(9, 50) - 9.1, 68.4, 18.2, 9.2, PANEL, BLUE, "09:40  Evidence", "ESC-2108 opened.\nFirmware, region,\nrelease, GPU type.", BLUE)
    card(x_at(11, 25) - 9.3, 80.0, 18.6, 9.0, PANEL, PURPLE, "10:05  Anyone else?", "Open-ticket search.\nNo other match yet.", PURPLE)
    card(x_at(14, 55) - 9.0, 68.6, 18.0, 9.2, PANEL, PURPLE, "15:22  Second customer", "TCK-18467\nQuantaForge, same\nsignature.", PURPLE)
    # Keep the pattern card entirely left of the 16:35 handoff line.
    pattern_w = 16.4
    card(handoff_x - 1.3 - pattern_w, 80.2, pattern_w, 8.8, SOFT_PURPLE, PURPLE, "16:10  Pattern", "Two unrelated\ncustomers + shared\ninfra confirmed.", PURPLE)

    card(x_at(18, 40) - 9.3, 79.8, 18.6, 9.2, PANEL, BLUE, "18:02  Impact to bridge", "Rivermark Bio joins.\nTCK-18502 linked to\nINC-441.", BLUE)
    confirm_w = 19.4
    card(min(x1 - confirm_w - 0.4, x_at(23, 23) - confirm_w / 2), 68.2, confirm_w, 9.4, PANEL, GREEN, "23:05–23:41  Confirm", "Per-account recovery:\nHelio Labs, QuantaForge,\nRivermark Bio.", GREEN)

    # Incident-lane cards
    text(
        ax, (3.0 + handoff_x - 1.2) / 2, inc_y + inc_h / 2 - 1.0,
        "Incident lane is quiet\nuntil the handoff.",
        ha="center", fontsize=10, color=MUTED, style="italic", linespacing=1.35,
    )

    card(x_at(16, 40) + 1.0, 42.8, 20.2, 9.4, SOFT_PURPLE, PURPLE, "16:35  INC-441", "Handoff package:\nsymptom, customers,\nevidence, hypothesis.", PURPLE)
    card(x_at(18, 20) - 9.4, 30.0, 20.8, 10.0, PANEL, ORANGE, "17:10  Pushback", "Blanket region reboot\nrejected — it would kill\nrunning training jobs.", ORANGE)
    card(x_at(22, 40) - 9.2, 42.8, 18.4, 9.4, SOFT_GREEN, GREEN, "22:40  Restoration", "Targeted drain and\nrollback of nic-fw-4.2.7.", GREEN)

    # Bottom panels: missed signal, roles, retro
    rounded(ax, FancyBboxPatch, 3.2, 5.4, 49.4, 15.4, facecolor=PANEL, edgecolor=LINE, lw=1.2, radius=0.5)
    rounded(ax, FancyBboxPatch, 3.2, 16.6, 2.8, 4.2, facecolor=ORANGE, edgecolor="none", lw=0, radius=0.3)
    text(ax, 7.6, 18.6, "Missed early signal  ·  15 Nov 19:40", fontsize=11, fontweight="semibold")
    text(
        ax, 7.6, 11.8,
        "TCK-18390 for Helio Labs was closed as\n"
        "isolated. Shared-infra fields were not\n"
        "captured, so the morning search could not\n"
        "match it.",
        fontsize=9.5, color=MUTED, va="center", linespacing=1.3,
    )

    rounded(ax, FancyBboxPatch, 54.4, 5.4, 55.0, 15.4, facecolor=PANEL, edgecolor=LINE, lw=1.2, radius=0.5)
    rounded(ax, FancyBboxPatch, 54.4, 16.6, 2.8, 4.2, facecolor=BLUE, edgecolor="none", lw=0, radius=0.3)
    text(ax, 58.8, 18.6, "Role split at handoff", fontsize=11, fontweight="semibold")
    text(
        ax, 58.8, 12.0,
        "Incident manager owns restoration, the bridge,\n"
        "the status page, and broad communications.\n"
        "Escalation manager owns key-account intake,\n"
        "executive updates, and per-account confirmation.",
        fontsize=9.5, color=MUTED, va="center", linespacing=1.3,
    )

    rounded(ax, FancyBboxPatch, 111.2, 5.4, 47.6, 15.4, facecolor=PANEL, edgecolor=LINE, lw=1.2, radius=0.5)
    rounded(ax, FancyBboxPatch, 111.2, 16.6, 2.8, 4.2, facecolor=GREEN, edgecolor="none", lw=0, radius=0.3)
    text(ax, 115.6, 18.6, "Retro  ·  23 Nov", fontsize=11, fontweight="semibold")
    text(
        ax, 115.6, 12.0,
        "Time to detect pattern: 8h 21m.\n"
        "Actions are tracked to evidence.\n"
        "No-recurrence window: 14 days\n"
        "from restoration (example period).",
        fontsize=9.5, color=MUTED, va="center", linespacing=1.3,
    )

    return fig


def make_funnel(data, plt, FancyBboxPatch, Polygon, FancyArrowPatch):
    fig, ax = plt.subplots(figsize=(16.2, 9.8))
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    ax.set_xlim(0, 162)
    ax.set_ylim(0, 98)
    ax.axis("off")
    ax.set_facecolor(PAGE)
    fig.patch.set_facecolor(PAGE)

    funnel = data["funnel"]
    tickets = funnel["tickets"]
    escalations = funnel["escalations"]
    incidents = funnel["incidents"]
    review = funnel["escalations_needing_pattern_review"]

    text(ax, 3.2, 93.0, "Example weekly funnel: tickets, escalations, incidents", fontsize=22, fontweight="bold")
    text(
        ax, 3.2, 88.6,
        "Invented volume for a fictional GPU cloud, example week starting 16 Nov 2026.\n"
        "The escalations that did not become incidents still need pattern review. This is not a live score.",
        fontsize=11, color=MUTED, va="top", linespacing=1.35,
    )
    footer(fig, "escalation to incident")

    # Horizontal funnel stages
    mid_y = 56.5
    stages = [
        {"count": tickets, "label": "Tickets", "sub": "Opened in the week", "fill": SOFT_BLUE, "edge": BLUE, "ink": BLUE, "x": 4.0, "w": 34.0, "h": 42.0},
        {"count": escalations, "label": "Escalations", "sub": "Including ESC-2108", "fill": SOFT_PURPLE, "edge": PURPLE, "ink": PURPLE, "x": 52.5, "w": 28.5, "h": 30.0},
        {"count": incidents, "label": "Incidents", "sub": "Including INC-441", "fill": SOFT_GREEN, "edge": GREEN, "ink": GREEN, "x": 99.5, "w": 24.5, "h": 22.0},
    ]

    for i, stage in enumerate(stages):
        x, w, h = stage["x"], stage["w"], stage["h"]
        y = mid_y - h / 2
        rounded(ax, FancyBboxPatch, x, y, w, h, facecolor=stage["fill"], edgecolor=stage["edge"], lw=1.8, radius=0.7, z=3)
        text(ax, x + w / 2, mid_y + 7.2, stage["label"], ha="center", fontsize=13, color=stage["ink"], fontweight="semibold")
        text(ax, x + w / 2, mid_y + 0.6, str(stage["count"]), ha="center", fontsize=32, color=stage["ink"], fontweight="bold")
        text(ax, x + w / 2, mid_y - 8.0, stage["sub"], ha="center", fontsize=10, color=MUTED)
        if i < len(stages) - 1:
            nxt = stages[i + 1]
            ax.annotate(
                "",
                xy=(nxt["x"] - 0.2, mid_y),
                xytext=(x + w + 0.2, mid_y),
                arrowprops=dict(arrowstyle="-|>", color=LINE, lw=2.0, mutation_scale=14),
                zorder=3,
            )

    # Conversion labels sit in the gaps, above the arrows.
    def gap_center(left, right):
        return (left["x"] + left["w"] + right["x"]) / 2

    text(ax, gap_center(stages[0], stages[1]), mid_y + 8.8, f"{escalations / tickets * 100:.0f}% of tickets", ha="center", fontsize=9.2, color=MUTED, fontweight="semibold")
    text(ax, gap_center(stages[1], stages[2]), mid_y + 8.8, f"{incidents / escalations * 100:.0f}% of escalations", ha="center", fontsize=9.2, color=MUTED, fontweight="semibold")

    # Orange branch: drop from the escalations box into the review callout.
    esc = stages[1]
    review_box_x, review_box_y, review_box_h = 66.0, 8.8, 24.0
    start_x = max(review_box_x + 8.0, esc["x"] + esc["w"] * 0.68)
    start_y = mid_y - esc["h"] / 2
    end_y = review_box_y + review_box_h
    ax.plot([start_x, start_x], [start_y, end_y + 0.9], color=ORANGE, lw=1.7, zorder=3, clip_on=False)
    ax.annotate(
        "",
        xy=(start_x, end_y + 0.05),
        xytext=(start_x, end_y + 0.9),
        arrowprops=dict(arrowstyle="-|>", color=ORANGE, lw=1.7, mutation_scale=11),
        zorder=4,
    )

    rounded(ax, FancyBboxPatch, 66.0, 8.8, 92.6, 24.0, facecolor=SOFT_ORANGE, edgecolor=ORANGE, lw=1.6, radius=0.6, z=3)
    text(ax, 70.0, 28.4, "Still need pattern review", fontsize=14, color=ORANGE, fontweight="semibold")
    text(ax, 148.8, 20.6, str(review), ha="right", fontsize=32, color=ORANGE, fontweight="bold")
    text(
        ax, 70.0, 17.6,
        f"{review} of the {escalations} escalations did not become incidents.\n"
        "A single-customer escalation can be the first report of a later\n"
        "incident, as ESC-2108 was in this example. Those cases still need\n"
        "a signature search and a shared-infra check.",
        fontsize=10.2, color=INK, va="center", linespacing=1.32,
    )

    # Bottom legend / formula
    rounded(ax, FancyBboxPatch, 4.0, 8.8, 58.4, 24.0, facecolor=PANEL, edgecolor=LINE, lw=1.2, radius=0.55)
    text(ax, 7.2, 28.4, "How the counts relate", fontsize=13, fontweight="semibold")
    text(
        ax, 7.2, 18.6,
        f"{escalations} escalations  −  {incidents} incidents   =   {review}\n"
        "needing pattern review\n\n"
        "300 tickets and 5 incidents are invented weekly\n"
        "volumes, labeled example data only.",
        fontsize=10.2, color=MUTED, va="center", linespacing=1.32,
    )

    return fig


def write_charts(data, out_dir):
    matplotlib, plt, FancyBboxPatch, FancyArrowPatch, Polygon = require_plotting()
    register_inter()
    _apply_style(plt)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    figures = (
        (CHARTS[0], make_swimlane(data, plt, FancyBboxPatch)),
        (CHARTS[1], make_funnel(data, plt, FancyBboxPatch, Polygon, FancyArrowPatch)),
    )
    written = []
    for name, fig in figures:
        path = out / name
        fig.savefig(path, dpi=180, facecolor=PAGE, edgecolor="none")
        plt.close(fig)
        written.append(path)
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate escalation-to-incident example PNGs.")
    parser.add_argument("--data", default=str(DEFAULT_DATA), help="Path to the example JSON.")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output directory for the PNGs.")
    args = parser.parse_args(argv)
    data = load_example(args.data)
    paths = write_charts(data, args.out)
    for path in paths:
        print(path)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except IncidentChartFailure as exc:
        print(f"{exc.failure_class}: {exc}", file=sys.stderr)
        raise SystemExit(1)
