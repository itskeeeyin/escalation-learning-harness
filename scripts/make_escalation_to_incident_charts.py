"""Generate the example escalation-to-incident overview figures with open-diagram.

Reads examples/escalation-to-incident.example.json and writes two stamped
figures: a swimlane timeline of the escalation and incident lanes, and a
weekly tickets-to-escalations-to-incidents funnel. Every chart is stamped
EXAMPLE DATA.

The page is light (#f6f7fb) and the type is Inter (bundled with
open-diagram). Boxes use blue, purple, green, and orange.

PNG export uses cairosvg, not Chrome (ChromeHeadlessDidNotFinish).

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
SCRIPTS = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from diagram_render import (
    BLUE,
    GREEN,
    INK,
    LINE,
    MUTED,
    ORANGE,
    PAGE,
    PANEL,
    PURPLE,
    SOFT_BLUE,
    SOFT_GREEN,
    SOFT_ORANGE,
    SOFT_PURPLE,
    STAMP,
    STAMP_NOTE,
    require_open_diagram,
    runbook_theme,
    save_diagram,
)

DEFAULT_DATA = ROOT / "examples" / "escalation-to-incident.example.json"
DEFAULT_OUT = ROOT / "docs" / "images"

CHARTS = (
    "escalation-to-incident-swimlane.png",
    "escalation-to-incident-funnel.png",
)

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




def _theme(link_labels=None, statuses=None, **overrides):
    _, _, _, _, _, Status, _, _ = require_open_diagram()
    if statuses is None:
        statuses = {
            "blue": Status("Escalation lane", stroke=BLUE, fill=SOFT_BLUE),
            "purple": Status("Handoff / pattern", stroke=PURPLE, fill=SOFT_PURPLE),
            "green": Status("Recovery", stroke=GREEN, fill=SOFT_GREEN),
            "orange": Status("Incident lane / review", stroke=ORANGE, fill=SOFT_ORANGE),
        }
    return runbook_theme(link_labels=link_labels, statuses=statuses, **overrides)


def _event(title, body, tone, width, name, status=None):
    _, _, _, _, Panel, _, _, Tiles = require_open_diagram()
    lines = body.split("\n") if isinstance(body, str) else list(body)
    kwargs = dict(tone=tone, width=width, name=name)
    if status:
        kwargs["status"] = status
    return Panel(
        title,
        Tiles(lines, cols=1),
        **kwargs,
    )


def make_swimlane(data):
    """Two lanes, split at the handoff. Times stay on the cards.

    A to-scale clock axis is not used: open-diagram rejects overlapping
    blocks (DiagramLayoutFailed), so a precise 08:00–24:00 placement of
    every card cannot be laid out faithfully. Content is unchanged.
    """
    _, _, Diagram, Note, Panel, _, _, Tiles = require_open_diagram()
    metric = data["time_to_detect_pattern"]
    theme = _theme(
        min_text=9.5,
        panel_title=13,
        panel_sub=10.5,
        tile=11,
        small=10,
        col_gap=28,
        row_gap=28,
        min_gap=24,
        tile_max_w=520,
    )
    d = Diagram(
        "From a single escalation to a multi-customer incident",
        subtitle=(
            "Example GPU cloud case EX-E2I-1. Invented customers: Helio Labs, "
            "QuantaForge, and Rivermark Bio. Two lanes, with the handoff at "
            "incident declaration on 16 Nov 2026, 08:00–24:00. This is not a live score."
        ),
        tag=STAMP,
        theme=theme,
        note=Note(
            "Time to detect pattern",
            f"{metric['label']}   ·   first report  →  incident declared",
        ),
    )

    esc_label = Panel("Escalation management", width=210, status="blue", tone="blue", name="esc-label")
    inc_label = Panel("Incident management", width=210, status="orange", tone="orange", name="inc-label")
    first = _event("08:14  First report", "TCK-18421\nHelio Labs", "blue", 180, "first")
    evidence = _event(
        "09:40  Evidence",
        "ESC-2108 opened.\nFirmware, region,\nrelease, GPU type.",
        "blue",
        200,
        "evidence",
    )
    anyone = _event(
        "10:05  Anyone else?",
        "Open-ticket search.\nNo other match yet.",
        "purple",
        200,
        "anyone",
    )
    second = _event(
        "15:22  Second customer",
        "TCK-18467\nQuantaForge, same\nsignature.",
        "purple",
        200,
        "second",
    )
    pattern = _event(
        "16:10  Pattern",
        "Two unrelated\ncustomers + shared\ninfra confirmed.",
        "purple",
        200,
        "pattern",
    )
    quiet = Panel(
        "Incident lane is quiet until the handoff.",
        width=440,
        name="quiet",
        tone="neutral",
    )
    handoff = Panel(
        "Handoff  ·  16:35  ·  INC-441 declared",
        Tiles(["8h 21m to detect the pattern"], cols=1),
        status="purple",
        tone="purple",
        width=340,
        name="handoff-pill",
    )
    inc441 = _event(
        "16:35  INC-441",
        "Handoff package:\nsymptom, customers,\nevidence, hypothesis.",
        "purple",
        230,
        "inc-441",
    )
    impact = _event(
        "18:02  Impact to bridge",
        "Rivermark Bio joins.\nTCK-18502 linked to\nINC-441.",
        "blue",
        220,
        "impact",
    )
    confirm = _event(
        "23:05–23:41  Confirm",
        "Per-account recovery:\nHelio Labs, QuantaForge,\nRivermark Bio.",
        "green",
        230,
        "confirm",
    )
    pushback = _event(
        "17:10  Pushback",
        "Blanket region reboot\nrejected — it would kill\nrunning training jobs.",
        "orange",
        240,
        "pushback",
    )
    restoration = _event(
        "22:40  Restoration",
        "Targeted drain and\nrollback of nic-fw-4.2.7.",
        "green",
        220,
        "restoration",
    )
    missed = Panel(
        "Missed early signal  ·  15 Nov 19:40",
        Tiles(
            [
                "TCK-18390 for Helio Labs was closed as isolated.",
                "Shared-infra fields were not captured, so the morning",
                "search could not match it.",
            ],
            cols=1,
        ),
        status="orange",
        tone="orange",
        width=400,
        name="missed",
    )
    roles = Panel(
        "Role split at handoff",
        Tiles(
            [
                "Incident manager owns restoration, the bridge,",
                "the status page, and broad communications.",
                "Escalation manager owns key-account intake,",
                "executive updates, and per-account confirmation.",
            ],
            cols=1,
        ),
        status="blue",
        tone="blue",
        width=430,
        name="roles",
    )
    retro = Panel(
        "Retro  ·  23 Nov",
        Tiles(
            [
                "Time to detect pattern: 8h 21m.",
                "Actions are tracked to evidence.",
                "No-recurrence window: 14 days",
                "from restoration (example period).",
            ],
            cols=1,
        ),
        status="green",
        tone="green",
        width=360,
        name="retro",
    )

    GAP = 36

    def next_row(blocks, *new_blocks, x=None, gap=GAP):
        """Place the first new block under the tallest of `blocks`."""
        bottom = max(b.bottom for b in blocks)
        first_new = new_blocks[0]
        placed = [d.add(first_new, blocks[0].x if x is None else x, bottom + gap)]
        for block in new_blocks[1:]:
            placed.append(d.right_of(placed[-1], block, gap=28, align="top"))
        return placed

    # Escalation events in one row, then the quiet incident lane under the tallest card.
    esc_row = d.columns(
        [[esc_label], [first], [evidence], [anyone], [second], [pattern]],
        gap=28,
        valign="center",
        same_width=False,
    )
    esc_placed = [col[0] for col in esc_row]
    inc_label_p, quiet_p = next_row(esc_placed, inc_label, quiet)
    handoff_p, inc441_p = next_row([inc_label_p, quiet_p], handoff, inc441, gap=48)
    after_esc = next_row([handoff_p, inc441_p], impact, confirm, gap=48)
    after_inc = next_row(after_esc, pushback, restoration)
    next_row(after_inc + after_esc, missed, roles, retro, gap=48)
    return d


def make_funnel(data):
    funnel = data["funnel"]
    tickets = funnel["tickets"]
    escalations = funnel["escalations"]
    incidents = funnel["incidents"]
    review = funnel["escalations_needing_pattern_review"]
    ticket_pct = f"{escalations / tickets * 100:.0f}% of tickets"
    esc_pct = f"{incidents / escalations * 100:.0f}% of escalations"

    _, _, Diagram, _, Panel, Status, _, Tiles = require_open_diagram()
    theme = _theme(
        link_labels={"flow": "converts", "review": "still need review"},
        statuses={
            "tickets": Status("Tickets", stroke=BLUE, fill=SOFT_BLUE),
            "escalations": Status("Escalations", stroke=PURPLE, fill=SOFT_PURPLE),
            "incidents": Status("Incidents", stroke=GREEN, fill=SOFT_GREEN),
            "review": Status("Still need pattern review", stroke=ORANGE, fill=SOFT_ORANGE),
        },
        panel_title=22,
        tile_max_w=560,
    )
    d = Diagram(
        "Example weekly funnel: tickets, escalations, incidents",
        subtitle=(
            "Invented volume for a fictional GPU cloud, example week starting 16 Nov 2026. "
            "The escalations that did not become incidents still need pattern review. "
            "This is not a live score."
        ),
        tag=STAMP,
        theme=theme,
    )
    tickets_p = Panel(
        str(tickets),
        Tiles(["Opened in the week"], cols=1),
        sub="Tickets",
        status="tickets",
        tone="blue",
        width=280,
        name="tickets",
    )
    escalations_p = Panel(
        str(escalations),
        Tiles(["Including ESC-2108"], cols=1),
        sub="Escalations",
        status="escalations",
        tone="purple",
        width=240,
        name="escalations",
    )
    incidents_p = Panel(
        str(incidents),
        Tiles(["Including INC-441"], cols=1),
        sub="Incidents",
        status="incidents",
        tone="green",
        width=200,
        name="incidents",
    )
    how = Panel(
        "How the counts relate",
        Tiles(
            [
                f"{escalations} escalations  −  {incidents} incidents   =   {review} needing pattern review",
                "300 tickets and 5 incidents are invented weekly volumes, labeled example data only.",
            ],
            cols=1,
        ),
        width=400,
        name="how",
        tone="neutral",
    )
    review_p = Panel(
        str(review),
        Tiles(
            [
                f"{review} of the {escalations} escalations did not become incidents.",
                "A single-customer escalation can be the first report of a later incident, as ESC-2108 was in this example.",
                "Those cases still need a signature search and a shared-infra check.",
            ],
            cols=1,
        ),
        sub="Still need pattern review",
        status="review",
        tone="orange",
        width=620,
        name="review",
    )
    t, e, i = d.columns([[tickets_p], [escalations_p], [incidents_p]], gap=120, valign="center")
    t, e, i = t[0], e[0], i[0]
    # Route conversion labels above the boxes so they do not sit on the panels.
    above = min(t.y, e.y, i.y) - 28
    d.link(t, e, kind="flow", label=ticket_pct, start="top", end="top", via_y=above)
    d.link(e, i, kind="flow", label=esc_pct, start="top", end="top", via_y=above)
    how_p = d.below(t, how, gap=56, align="left")
    review_placed = d.right_of(how_p, review_p, gap=28, align="top")
    d.link(e, review_placed, kind="review", start="bottom", end="top")
    return d


def write_charts(data, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, diagram in (
        (CHARTS[0], make_swimlane(data)),
        (CHARTS[1], make_funnel(data)),
    ):
        path = out / name
        save_diagram(diagram, path, png=True)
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
    except Exception as exc:
        failure = getattr(exc, "failure_class", type(exc).__name__)
        print(f"{failure}: {exc}", file=sys.stderr)
        raise SystemExit(1)
