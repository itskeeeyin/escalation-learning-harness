"""Generate the process overview SVGs with open-diagram.

These five figures were previously hand-drawn SVGs. Content is unchanged:
the learning loop, how influence is measured, who owns each decision,
benefits and current limits, and the sample tool replay.

The page is light (#f6f7fb) and the type is Inter (bundled with
open-diagram). Boxes use blue, purple, green, and orange.

SVG only: these figures are embedded as SVG. Chrome is not used.

    python3 scripts/make_process_diagrams.py
    python3 scripts/make_process_diagrams.py --out docs/images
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
    PURPLE,
    SOFT_BLUE,
    SOFT_GREEN,
    SOFT_ORANGE,
    SOFT_PURPLE,
    require_open_diagram,
    runbook_theme,
    save_diagram,
)

DEFAULT_OUT = ROOT / "docs" / "images"

CHARTS = (
    "learning-loop.svg",
    "measuring-influence.svg",
    "main-players.svg",
    "benefits-and-limits.svg",
    "integrations.svg",
)


class ProcessDiagramFailure(Exception):
    """Base class. ``failure_class`` is the class name."""

    def __init__(self, message):
        self.failure_class = type(self).__name__
        super().__init__(message)


class ProcessDiagramUnknown(ProcessDiagramFailure):
    pass


def _theme(**overrides):
    overrides.setdefault("tile_max_w", 560)
    theme = runbook_theme(
        link_labels={"flow": "flow"},
        **overrides,
    )
    theme.statuses = {}
    return theme


def _panel(title, lines, tone, width, name, sub=None):
    _, _, _, _, Panel, _, _, Tiles = require_open_diagram()
    return Panel(
        title,
        Tiles(list(lines), cols=1),
        sub=sub,
        tone=tone,
        width=width,
        name=name,
    )


def make_learning_loop():
    _, _, Diagram, _, _, _, _, _ = require_open_diagram()
    d = Diagram(
        "Escalation learning loop",
        subtitle="A proposed company-wide process, illustrated by one fictional practice case.",
        theme=_theme(),
        legend=False,
    )
    evidence = _panel(
        "Case evidence",
        [
            "Customer report and impact",
            "Event records and guidance",
            "Recovery validation",
            "Customer acceptance",
            "Prior confirmed cases",
            "Team completion evidence",
        ],
        "blue",
        280,
        "evidence",
    )
    engage = _panel(
        "1. Engage and coordinate",
        [
            "Triage the case, propose a priority, and draft updates.",
            "The escalation manager approves the customer draft.",
        ],
        "purple",
        480,
        "engage",
    )
    recover = _panel(
        "2. Confirm recovery and review the cause",
        [
            "Use validation and customer acceptance. Compare earlier",
            "cases using the same mechanism and product surface.",
        ],
        "orange",
        480,
        "recover",
    )
    follow = _panel(
        "3. Assign and verify follow-up",
        [
            "Approve named owners and acceptance criteria.",
            "Verify each action before closing the learning record.",
        ],
        "green",
        480,
        "follow",
    )
    outputs = _panel(
        "Decision records",
        [
            "Approved customer preview",
            "Executive update draft",
            "Root cause and contributing factor",
            "Corrective and preventive actions",
            "Verification and decision history",
            "Recurrence review commitment",
        ],
        "green",
        300,
        "outputs",
    )
    feedback = _panel(
        "Proposed production feedback loop",
        [
            "A recurrence review can reopen follow-up work and feed product planning.",
            "The demo records the review commitment.",
        ],
        "orange",
        1100,
        "feedback",
    )
    evidence_p, mid, outputs_p = d.columns(
        [[evidence], [engage, recover, follow], [outputs]],
        gap=48,
        valign="center",
        same_width=False,
    )
    d.link(evidence_p[0], mid[0], kind="flow", start="right", end="left")
    d.link(mid[0], mid[1], kind="flow", start="bottom", end="top")
    d.link(mid[1], mid[2], kind="flow", start="bottom", end="top")
    d.link(mid[2], outputs_p[0], kind="flow", start="right", end="left")
    d.below(mid[2], feedback, gap=36, align="center", width=1100)
    return d


def make_measuring_influence():
    _, _, Diagram, Note, _, _, _, _ = require_open_diagram()
    d = Diagram(
        "How influence is measured",
        subtitle=(
            "A lesson is accepted in the owner team's own system, then checked "
            "to see if it held. Example only."
        ),
        theme=_theme(),
        legend=False,
        note=Note(
            "A repeat of a closed lesson reopens it.",
            "The target for those repeats is zero.",
        ),
    )
    escalations = _panel(
        "Escalations",
        [
            "The case is triaged.",
            "A person approves the priority and the customer update.",
        ],
        "blue",
        220,
        "escalations",
    )
    bank = _panel(
        "Lessons bank",
        [
            "Created from the case.",
            "Routed to one owner.",
            "Accepted, with a link back.",
            "Implemented, then verified.",
            "Held, or a repeat reopens it.",
        ],
        "green",
        230,
        "bank",
    )
    teams = [
        ("Support", "Training, plus a runbook to rehearse.", "purple"),
        ("Customer Success", "Health update, outreach, renewal note.", "green"),
        ("Technical account managers", "Including strategic TAMs. Runbook, account check, QBR note.", "orange"),
        ("Solutions Architects", "A solution pattern for the next design.", "blue"),
        ("Data center / hardware operations", "A hardware check before customers see it.", "purple"),
        ("Product management", "Clearer warning, screen, or guide.", "green"),
        ("Field / professional services engineers", "A tool or check that avoids an escalation.", "orange"),
        ("Engineering", "Fix the defect, or change the part.", "blue"),
    ]
    team_panels = [
        _panel(title, [body], tone, 360, f"team-{i}")
        for i, (title, body, tone) in enumerate(teams)
    ]
    scorecard = _panel(
        "How you are measured",
        [
            "Influence: what got finished.",
            "Outcome: did it come back?",
            "AI loop: cited, with a person on every action.",
            "By team: acceptance, time to accept, time to implement, verified, and repeats.",
            "Baseline, change, how measured, and whether it held.",
            "Figures in the demo are an example, not a track record.",
        ],
        "green",
        340,
        "scorecard",
    )
    baseline = _panel(
        "Baseline, in the first 30–60 days",
        [
            "Read the last 2–4 quarters from the tools already in use.",
            "Talk with support, the account team, engineering, and a few customers.",
            "If the tags disagree, define them, tag from day one, and use the first",
            "full quarter as the baseline. No new system of record.",
        ],
        "orange",
        1180,
        "baseline",
    )
    cols = d.columns(
        [[escalations], [bank], team_panels, [scorecard]],
        gap=40,
        valign="center",
        same_width=False,
    )
    d.link(cols[0][0], cols[1][0], kind="flow", start="right", end="left")
    d.link(cols[1][0], cols[2][3], kind="flow", start="right", end="left")
    d.link(cols[2][3], cols[3][0], kind="flow", start="right", end="left")
    d.below(cols[2][-1], baseline, gap=36, align="center", width=1180)
    return d


def make_main_players():
    _, _, Diagram, _, _, _, _, _ = require_open_diagram()
    d = Diagram(
        "Who owns each decision",
        subtitle=(
            "The demo uses one reviewer to play the escalation manager, "
            "team owners, and executive sponsor."
        ),
        theme=_theme(),
        legend=False,
    )
    top = [
        _panel(
            "Customer",
            [
                "Reports impact and confirms whether",
                "the rebuilt workflow supports the rollout.",
            ],
            "blue",
            360,
            "customer",
        ),
        _panel(
            "Escalation manager",
            [
                "Owns the case and customer update.",
                "Signs off on recovery, the plan, and closure.",
            ],
            "orange",
            360,
            "manager",
        ),
        _panel(
            "Workflow agents",
            [
                "Read case evidence and propose findings,",
                "communications, and owner assignments.",
            ],
            "purple",
            360,
            "agents",
        ),
    ]
    mid = [
        _panel(
            "Engineering and Product & Design",
            [
                "Test discard safeguards and verify that",
                "customers understand the warning.",
            ],
            "green",
            360,
            "eng-product",
        ),
        _panel(
            "Support and Customer Success",
            [
                "Improve triage guidance and verify",
                "the next rollout with the customer.",
            ],
            "green",
            360,
            "support-cs",
        ),
        _panel(
            "Documentation & Enablement",
            [
                "Publish safe editing and rebuild guidance.",
            ],
            "blue",
            360,
            "docs",
        ),
    ]
    bot = [
        _panel(
            "Operations & Analytics",
            [
                "Measure confirmed repeat escalations",
                "relative to draft-edit activity.",
            ],
            "purple",
            360,
            "ops",
        ),
        _panel(
            "Executive leadership",
            [
                "Reviews residual risk after team sign-off",
                "and sets the next review.",
            ],
            "orange",
            360,
            "exec",
        ),
        _panel(
            "Verification rule",
            [
                "Each action requires acceptance criteria,",
                "completion evidence, and reviewer sign-off.",
            ],
            "orange",
            360,
            "verify",
        ),
    ]
    d.columns([list(col) for col in zip(top, mid, bot)], gap=28, valign="top")
    return d


def make_benefits_and_limits():
    _, _, Diagram, _, _, _, _, _ = require_open_diagram()
    d = Diagram(
        "Benefits and current limits",
        subtitle=(
            "The replay tests workflow rules. A production pilot would "
            "measure the business outcomes."
        ),
        theme=_theme(),
        legend=False,
    )
    benefits = [
        _panel(
            "Accountability after recovery",
            [
                "Separate recovery and learning closure. Give each action",
                "an owner, a due date, and an acceptance criterion.",
            ],
            "green",
            520,
            "accountability",
        ),
        _panel(
            "Evidence behind decisions",
            [
                "Link the customer draft, root cause, and recurrence findings",
                "to source records the reviewer can inspect.",
            ],
            "green",
            520,
            "evidence",
        ),
        _panel(
            "Learning across teams",
            [
                "Turn a recurring product problem into changes for Product,",
                "Engineering, customer-facing teams, and leadership.",
            ],
            "blue",
            520,
            "learning",
        ),
    ]
    limits = [
        _panel(
            "One scripted case",
            [
                "The specialists use deterministic rules and synthetic evidence.",
                "Case coverage and output quality remain unmeasured in production.",
            ],
            "orange",
            520,
            "scripted",
        ),
        _panel(
            "One reviewer plays all roles",
            [
                "The reviewer role-plays team sign-off and can export",
                "the decision trace as JSON.",
            ],
            "orange",
            520,
            "reviewer",
        ),
        _panel(
            "Simulated results",
            [
                "Completion proofs and recurrence figures are fixtures.",
                "Live integrations and scheduled reviews are future work.",
            ],
            "orange",
            520,
            "simulated",
        ),
    ]
    d.columns([benefits, limits], gap=40, valign="top")
    return d


def make_integrations():
    _, _, Diagram, _, _, _, _, _ = require_open_diagram()
    d = Diagram(
        "Sample tool replay",
        subtitle="Labeled fixtures only. No company instance is connected in the default mode.",
        theme=_theme(),
        legend=False,
    )
    inbound = _panel(
        "Inbound adapters",
        [
            "PagerDuty incident and timeline",
            "Slack incident-channel thread",
            "ServiceNow incident, problem, change",
            "Salesforce Case",
            "Pylon issue and account",
            "Each payload is marked _sample.",
            "Fields follow the public API shape.",
            "Inbound adapters parse fixtures.",
            "Live reads are not built yet.",
            "Live sends use env vars only after approval.",
        ],
        "blue",
        360,
        "inbound",
    )
    lesson = _panel(
        "Harness lesson",
        [
            "Map the signals onto one case.",
            "Incident closes at recovery.",
            "Problem and change stay linked.",
            "Product, Engineering, and Customer Success actions become follow-ups.",
            "A person approves a write before any adapter may send it.",
        ],
        "orange",
        400,
        "lesson",
    )
    writes = _panel(
        "Still proposed",
        [
            "Jira action-item tasks",
            "Slack thread status post",
            "ServiceNow work note",
            "Default execution is a dry run.",
            "Offline mode refuses the network.",
            "CI uses the fixtures only.",
        ],
        "green",
        300,
        "writes",
    )
    approval = _panel(
        "Human approval",
        [
            "Proposed, then approved, then dry-run.",
            "Jira, Slack, and ServiceNow sends use env vars only after approval.",
            "Not in the demo or CI.",
        ],
        "orange",
        1120,
        "approval",
    )
    left, mid, right = d.columns([[inbound], [lesson], [writes]], gap=40, valign="center", same_width=False)
    d.link(left[0], mid[0], kind="flow", start="right", end="left")
    d.link(mid[0], right[0], kind="flow", start="right", end="left")
    bottom = max(p.bottom for col in (left, mid, right) for p in col)
    d.add(approval, left[0].x, bottom + 36, width=1120)
    return d


BUILDERS = {
    "learning-loop.svg": make_learning_loop,
    "measuring-influence.svg": make_measuring_influence,
    "main-players.svg": make_main_players,
    "benefits-and-limits.svg": make_benefits_and_limits,
    "integrations.svg": make_integrations,
}


def write_diagrams(out_dir, names=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    chosen = list(names or CHARTS)
    unknown = [name for name in chosen if name not in BUILDERS]
    if unknown:
        raise ProcessDiagramUnknown("Unknown process diagram: " + ", ".join(unknown))
    written = []
    for name in chosen:
        path = out / name
        save_diagram(BUILDERS[name](), path, png=False)
        written.append(path)
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate process overview SVGs.")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output directory for the SVGs.")
    args = parser.parse_args(argv)
    try:
        paths = write_diagrams(args.out)
        for path in paths:
            print(path)
        return 0
    except Exception as exc:
        failure = getattr(exc, "failure_class", type(exc).__name__)
        print(f"error: {failure}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
