"""Generate the example lesson-attention charts.

Reads the example attention file through ``lesson_events.load_attention`` and
scores it with ``lesson_metrics.score_attention`` and ``score_artifact``.
This script does not recompute the index. It writes three SVG charts, a score
CSV, a weekly CSV, and a JSON export. Every chart is stamped EXAMPLE DATA.

The page is light (#f6f7fb) and the type is Inter. Freshness, activity,
engagement, and the index are blue, purple, green, and orange boxes.

Weeks before an artifact's last milestone have no index: ``score_artifact``
rejects an as-of date that still has a milestone ahead. Those weeks stay in
the export with the gap labeled, and the chart marks them "no index" instead
of inventing a number.

    python3 scripts/make_attention_charts.py
    python3 scripts/make_attention_charts.py --data examples/lesson-attention.example.json --out docs/images
"""

import argparse
import csv
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lesson_events import ACTIVITY_TYPES, EXAMPLE, LessonEventFailure, load_attention
from lesson_metrics import (
    AttentionConfig,
    LessonMetricFailure,
    score_artifact,
    score_attention,
)

DEFAULT_DATA = EXAMPLE
DEFAULT_OUT = ROOT / "docs" / "images"

CHARTS = (
    "lesson-attention-portfolio.svg",
    "lesson-attention-weekly.svg",
    "lesson-attention-stalled.svg",
)
SCORES_CSV = "lesson-attention-scores.csv"
WEEKLY_CSV = "lesson-attention-weekly.csv"
EXPORT_JSON = "lesson-attention.json"

PAGE = "#f6f7fb"
PANEL = "#ffffff"
INK = "#1b2433"
MUTED = "#5c677d"
LINE = "#d9deea"
BLUE = "#2f6fed"
PURPLE = "#7a4de0"
GREEN = "#1f9a62"
ORANGE = "#e06a12"
PLACEHOLDER = "#e7ebf5"
STAMP = "EXAMPLE DATA"
STAMP_NOTE = "EXAMPLE DATA — illustrative only, not a live score"

GAP_AHEAD = "later milestone still ahead"
GAP_NONE = "none scored"
GAP_SCORED = "scored"

SCORE_FIELDS = (
    "artifact_id", "title", "state", "team", "lifecycle", "wont_do", "scored",
    "attention", "freshness", "activity_score", "engagement_score", "stalled",
    "done", "days_since_milestone", "activity_count", "team_count",
    "new_collaborators", "example",
)
WEEKLY_FIELDS = (
    "week_ending", "week_start", "gap", "milestone_events", "activity_events",
    "new_collaborators", "scored_artifacts", "stalled_artifacts",
    "mean_freshness", "mean_activity_score", "mean_engagement_score",
    "mean_attention", "scored_artifact_ids", "waiting_artifact_ids",
    "unscored_artifact_ids",
)


class AttentionChartFailure(Exception):
    """Base class. ``failure_class`` is the class name."""

    def __init__(self, message):
        self.failure_class = type(self).__name__
        super().__init__(message)


class AttentionChartInputInvalid(AttentionChartFailure):
    pass


class AttentionChartFontMissing(AttentionChartFailure):
    pass


class AttentionChartDependencyMissing(AttentionChartFailure):
    pass


def load_for_charts(path=None):
    """Load the example attention file, or say which path is missing."""
    path = Path(path or DEFAULT_DATA)
    if not path.is_file():
        raise AttentionChartInputInvalid(f"Example attention file not found: {path}")
    return load_attention(path)


def _last_milestone(artifact):
    milestones = [event for event in artifact.events if event.track == "milestone"]
    if not milestones:
        raise AttentionChartInputInvalid(f"{artifact.id} has no milestone to chart.")
    return max(milestones, key=lambda event: (event.at, event.id))


def _sunday_on_or_after(day):
    return day + timedelta(days=(6 - day.weekday()) % 7)


def _mean(scores, name):
    if not scores:
        return None
    return round(sum(getattr(score, name) for score in scores) / len(scores), 4)


def build_weekly(loaded, config):
    """One row per week. The index is present only where score_artifact accepts the date."""
    as_of = date.fromisoformat(loaded["as_of"])
    artifacts = tuple(loaded["artifacts"])
    earliest = min(date.fromisoformat(event.at) for artifact in artifacts for event in artifact.events)
    week_end = _sunday_on_or_after(earliest)
    last_week = _sunday_on_or_after(as_of)
    rows = []
    while week_end <= last_week:
        start = week_end - timedelta(days=6)
        cutoff = min(week_end, as_of)
        eligible = []
        waiting = []
        for artifact in artifacts:
            milestone = _last_milestone(artifact)
            if date.fromisoformat(milestone.at) <= cutoff:
                eligible.append(score_artifact(artifact, cutoff, config))
            else:
                waiting.append(artifact.id)
        scored = [score for score in eligible if score.scored and score.attention is not None]
        if waiting and not eligible:
            gap = GAP_AHEAD
        elif not scored:
            gap = GAP_NONE
        else:
            gap = GAP_SCORED
        milestones = activity = collaborators = 0
        for artifact in artifacts:
            for event in artifact.events:
                day = date.fromisoformat(event.at)
                if day < start or day > cutoff:
                    continue
                if event.track == "milestone":
                    milestones += 1
                elif event.type in ACTIVITY_TYPES:
                    activity += 1
                if event.derived and event.is_new_collaborator:
                    collaborators += 1
        rows.append({
            "week_ending": week_end.isoformat(),
            "week_start": start.isoformat(),
            "gap": gap,
            "milestone_events": milestones,
            "activity_events": activity,
            "new_collaborators": collaborators,
            "scored_artifacts": len(scored),
            "stalled_artifacts": sum(1 for score in scored if score.stalled),
            "mean_freshness": _mean(scored, "freshness"),
            "mean_activity_score": _mean(scored, "activity_score"),
            "mean_engagement_score": _mean(scored, "engagement_score"),
            "mean_attention": _mean(scored, "attention"),
            "scored_artifact_ids": [score.artifact_id for score in scored],
            "waiting_artifact_ids": waiting,
            "unscored_artifact_ids": [score.artifact_id for score in eligible if not score.scored],
        })
        week_end += timedelta(days=7)
    if not rows:
        raise AttentionChartInputInvalid("Attention charts found no weeks to plot.")
    return rows


def build_report(loaded, config=None):
    """Snapshot from score_attention, plus a weekly series from score_artifact."""
    if not isinstance(loaded, dict) or not loaded.get("artifacts") or not loaded.get("as_of"):
        raise AttentionChartInputInvalid("Attention charts need loaded artifacts and as_of.")
    config = config or AttentionConfig()
    try:
        date.fromisoformat(loaded["as_of"])
    except (TypeError, ValueError) as exc:
        raise AttentionChartInputInvalid("as_of needs a YYYY-MM-DD date.") from exc
    scored = score_attention(loaded, config)
    by_id = {artifact.id: artifact for artifact in loaded["artifacts"]}
    scores = []
    for score in scored["scores"]:
        artifact = by_id.get(score.artifact_id)
        if artifact is None:
            raise AttentionChartInputInvalid(
                f"{score.artifact_id} was scored but is not in the loaded artifacts."
            )
        row = score.as_dict()
        row["title"] = artifact.title
        row["team"] = _last_milestone(artifact).team
        row["wont_do"] = artifact.wont_do
        row["lifecycle"] = artifact.lifecycle
        scores.append(row)
    weekly = build_weekly(loaded, config)
    return {
        "example": True,
        "label": "example data",
        "stamp": STAMP,
        "disclaimer": "Invented events for a personal project. This is not a live score.",
        "as_of": loaded["as_of"],
        "stall_days": config.stall_days,
        "freshness_weight": config.freshness_weight,
        "activity_weight": config.activity_weight,
        "engagement_weight": config.engagement_weight,
        "scores_from": "lesson_metrics.score_attention",
        "weekly_from": "lesson_metrics.score_artifact",
        "scores": scores,
        "weekly": weekly,
        "stalled": [row for row in scores if row["stalled"]],
    }


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return format_score(value)
    if isinstance(value, list):
        return "|".join(value)
    return str(value)


def write_exports(report, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    scores_path = out_dir / SCORES_CSV
    weekly_path = out_dir / WEEKLY_CSV
    json_path = out_dir / EXPORT_JSON
    with scores_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SCORE_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in report["scores"]:
            writer.writerow({field: _cell(row.get(field)) for field in SCORE_FIELDS})
    with weekly_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=WEEKLY_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in report["weekly"]:
            writer.writerow({field: _cell(row.get(field)) for field in WEEKLY_FIELDS})
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return scores_path, weekly_path, json_path


def format_score(value):
    if value is None:
        return "\u2014"
    rounded = round(float(value), 2)
    if abs(rounded - int(rounded)) < 1e-9:
        return str(int(rounded))
    text = f"{rounded:.2f}".rstrip("0").rstrip(".")
    return text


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
        for name in ("Inter-Regular.ttf", "Inter-SemiBold.ttf"):
            if name in found:
                continue
            matches = sorted(directory.rglob(name))
            if matches:
                found[name] = matches[0]
    regular = found.get("Inter-Regular.ttf")
    if regular is None:
        raise AttentionChartFontMissing(
            "Inter Regular is missing. Attention charts use Inter on a light page. "
            "Install Inter, or place Inter-Regular.ttf under ~/.local/share/fonts."
        )
    font_manager.fontManager.addfont(str(regular))
    semibold = found.get("Inter-SemiBold.ttf")
    if semibold is not None:
        font_manager.fontManager.addfont(str(semibold))
    return regular


def require_plotting():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Rectangle
    except ImportError as exc:
        raise AttentionChartDependencyMissing(
            "matplotlib is required to generate lesson-attention charts. "
            "Install the optional chart dependency: python3 -m pip install -r requirements-dev.txt"
        ) from exc
    register_inter()
    plt.rcParams.update({
        "figure.facecolor": PAGE,
        "savefig.facecolor": PAGE,
        "axes.facecolor": PANEL,
        "axes.edgecolor": LINE,
        "axes.labelcolor": INK,
        "text.color": INK,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "font.family": "Inter",
        "font.size": 11,
        "svg.fonttype": "none",
    })
    return plt, Rectangle


def stamp(fig):
    fig.text(
        0.985, 0.978, STAMP,
        ha="right", va="top", fontsize=12, color=ORANGE, fontweight="semibold",
    )
    fig.text(
        0.985, 0.016, STAMP_NOTE,
        ha="right", va="bottom", fontsize=9, color=ORANGE, fontweight="semibold",
    )
    fig.text(
        0.02, 0.016, "escalation-learning-harness · lesson attention",
        ha="left", va="bottom", fontsize=9, color=MUTED,
    )


def titles(fig, title, subtitle):
    fig.suptitle(title, x=0.02, ha="left", fontsize=18, fontweight="bold", color=INK, y=0.975)
    fig.text(0.02, 0.905, subtitle, fontsize=10.5, color=MUTED, va="top")


def save_svg(fig, path, title, plt):
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        path,
        format="svg",
        facecolor=fig.get_facecolor(),
        metadata={"Title": title, "Description": STAMP_NOTE},
    )
    plt.close(fig)


def _style_value_axis(ax, horizontal=False):
    ax.grid(axis="x" if horizontal else "y", color=LINE, lw=0.7, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(LINE)
    ax.spines["bottom"].set_color(LINE)


def chart_portfolio(report, plt, rectangle):
    rows = report["scores"]
    count = len(rows)
    fig, ax = plt.subplots(figsize=(13.6, 1.35 * count + 2.15))
    fig.subplots_adjust(left=0.035, right=0.975, top=0.78, bottom=0.07)
    ax.set_xlim(0, 100)
    ax.set_ylim(-0.62, count - 0.05)
    ax.axis("off")
    ax.set_facecolor(PAGE)
    origins = (62.0, 71.2, 80.4, 89.6)
    colors = (BLUE, PURPLE, GREEN, ORANGE)
    keys = ("freshness", "activity_score", "engagement_score", "attention")
    names = ("Freshness", "Activity", "Engagement", "Attention")
    box_w, box_h = 8.0, 0.42
    for name, origin, color in zip(names, origins, colors):
        ax.text(
            origin + box_w / 2, count - 0.55, name,
            ha="center", va="bottom", fontsize=9, color=color, fontweight="semibold",
        )
    for index, row in enumerate(rows):
        y = count - 1 - index
        ax.add_patch(rectangle(
            (0.3, y - 0.40), 99.4, 0.80,
            facecolor=PANEL, edgecolor=LINE, linewidth=1.1, zorder=1,
        ))
        ax.text(
            1.5, y + 0.12, row["title"],
            ha="left", va="center", fontsize=12, color=INK, fontweight="semibold", zorder=2,
        )
        if row["stalled"]:
            flag = "stalled"
        elif row["wont_do"]:
            flag = "won't do"
        elif not row["scored"]:
            flag = "not scored"
        else:
            flag = "open"
        meta = f"{row['artifact_id']}   ·   {row['state']}   ·   {row['team']}   ·   {flag}"
        ax.text(1.5, y - 0.16, meta, ha="left", va="center", fontsize=9, color=MUTED, zorder=2)
        for key, origin, color in zip(keys, origins, colors):
            ax.add_patch(rectangle(
                (origin, y - box_h / 2), box_w, box_h,
                facecolor=color, edgecolor="none", linewidth=0, zorder=2,
            ))
            ax.text(
                origin + box_w / 2, y, format_score(row[key]),
                ha="center", va="center", fontsize=12, color="#ffffff",
                fontweight="semibold", zorder=3,
            )
    titles(
        fig,
        "Portfolio view",
        "Example artifacts. Blue, purple, green, and orange boxes are freshness, activity, engagement, and the index. Done and Held are not scored.",
    )
    stamp(fig)
    return fig


def chart_weekly(report, plt):
    weekly = report["weekly"]
    count = len(weekly)
    fig, (events, index) = plt.subplots(
        2, 1, figsize=(13.6, 8.6), sharex=True,
        gridspec_kw={"height_ratios": [1, 1.25], "hspace": 0.16},
    )
    fig.subplots_adjust(left=0.07, right=0.975, top=0.84, bottom=0.16)
    positions = list(range(count))
    width = 0.24
    event_series = (
        ("milestone_events", "Milestones", BLUE, -width),
        ("activity_events", "Activity", PURPLE, 0),
        ("new_collaborators", "New collaborators", GREEN, width),
    )
    for key, label, color, shift in event_series:
        events.bar(
            [pos + shift for pos in positions],
            [row[key] for row in weekly],
            width=width * 0.92, color=color, label=label, zorder=3,
        )
    events.set_ylabel("Events")
    events.legend(loc="upper right", frameon=False, ncol=3, fontsize=9)
    _style_value_axis(events)
    peak = max(row["milestone_events"] + row["activity_events"] for row in weekly)
    events.set_ylim(0, max(4, peak + 1))

    score_series = (
        ("mean_freshness", "Freshness", BLUE, -1.5),
        ("mean_activity_score", "Activity", PURPLE, -0.5),
        ("mean_engagement_score", "Engagement", GREEN, 0.5),
        ("mean_attention", "Attention", ORANGE, 1.5),
    )
    bar_w = 0.18
    for key, label, color, slot in score_series:
        xs = []
        ys = []
        for pos, row in enumerate(weekly):
            if row[key] is None:
                continue
            xs.append(pos + slot * bar_w)
            ys.append(row[key])
        index.bar(xs, ys, width=bar_w * 0.9, color=color, label=label, zorder=3)
    gaps = [pos for pos, row in enumerate(weekly) if row["gap"] == GAP_AHEAD]
    if gaps:
        index.bar(
            gaps, [10] * len(gaps), width=0.72, color=PLACEHOLDER,
            edgecolor=LINE, linewidth=0.8, zorder=2, label="No index yet",
        )
        mid = (gaps[0] + gaps[-1]) / 2
        index.text(
            mid, 16, "no index",
            ha="center", va="bottom", fontsize=9, color=MUTED, fontweight="semibold",
        )
    index.set_ylabel("Mean score")
    index.set_ylim(0, 108)
    index.legend(loc="upper right", frameon=False, ncol=3, fontsize=9)
    _style_value_axis(index)
    labels = [row["week_ending"][5:] for row in weekly]
    index.set_xticks(positions)
    index.set_xticklabels(labels, rotation=40, ha="right", fontsize=9)
    index.set_xlim(-0.6, count - 0.4)
    index.set_xlabel("Week ending")
    titles(
        fig,
        "Weekly series",
        (
            f"Example weeks through {report['as_of']}. "
            f"Gray boxes are no index: {GAP_AHEAD}. "
            "Means use only artifacts already scoreable."
        ),
    )
    stamp(fig)
    return fig


def chart_stalled(report, plt):
    rows = sorted(report["stalled"], key=lambda row: (-row["days_since_milestone"], row["artifact_id"]))
    fig, ax = plt.subplots(figsize=(13.4, 5.8))
    fig.subplots_adjust(left=0.40, right=0.96, top=0.78, bottom=0.16)
    stall = report["stall_days"]
    if not rows:
        ax.set_facecolor(PAGE)
        ax.axis("off")
        ax.text(
            0.5, 0.55, "No stalled artifacts in this example.",
            transform=ax.transAxes, ha="center", va="center", fontsize=14,
            color=GREEN, fontweight="semibold",
        )
    else:
        spots = list(range(len(rows)))
        days = [row["days_since_milestone"] for row in rows]
        ax.barh(spots, days, color=ORANGE, height=0.46, zorder=3, label="Days since last milestone")
        ax.axvline(stall, color=BLUE, ls="--", lw=1.5, zorder=4, label=f"{stall}-day stall line")
        ceiling = max(days)
        for spot, row in zip(spots, rows):
            ax.text(
                row["days_since_milestone"] + ceiling * 0.02, spot,
                f"{row['days_since_milestone']} days  ·  attention {format_score(row['attention'])}",
                va="center", ha="left", fontsize=10, color=INK,
            )
        ax.set_yticks(spots)
        ax.set_yticklabels([row["title"] for row in rows], fontsize=11, color=INK)
        ax.invert_yaxis()
        ax.set_xlabel("Days since the last milestone")
        ax.set_xlim(0, ceiling * 1.42)
        ax.set_ylim(len(rows) - 0.35, -0.65)
        _style_value_axis(ax, horizontal=True)
        ax.legend(loc="lower right", frameon=False, fontsize=9)
        ax.text(
            stall + ceiling * 0.015, -0.55, f"{stall}-day stall line",
            color=BLUE, fontsize=9, fontweight="semibold", va="bottom",
        )
    titles(
        fig,
        "Stalled artifacts",
        f"Open examples with no milestone for {stall} days. A won't-do artifact is not stalled and stays off this chart.",
    )
    stamp(fig)
    return fig


def render(report, plt, rectangle):
    return (
        (CHARTS[0], "Portfolio view", chart_portfolio(report, plt, rectangle)),
        (CHARTS[1], "Weekly series", chart_weekly(report, plt)),
        (CHARTS[2], "Stalled artifacts", chart_stalled(report, plt)),
    )


def write_charts(report, out_dir, plt, rectangle):
    out_dir = Path(out_dir)
    written = []
    for name, title, fig in render(report, plt, rectangle):
        path = out_dir / name
        save_svg(fig, path, title, plt)
        written.append(path)
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate example lesson-attention charts.")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help="Example attention JSON.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Directory for SVG, CSV, and JSON.")
    args = parser.parse_args(argv)
    try:
        report = build_report(load_for_charts(args.data))
        plt, rectangle = require_plotting()
        written = list(write_charts(report, args.out, plt, rectangle))
        written.extend(write_exports(report, args.out))
    except (AttentionChartFailure, LessonEventFailure, LessonMetricFailure) as exc:
        print(f"error: {exc.failure_class}: {exc}", file=sys.stderr)
        return 1
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
