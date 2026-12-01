"""Shared runbook palette and SVG-to-PNG for open-diagram figures.

PNG export uses cairosvg, not Chrome. open-diagram's built-in PNG path
launches headless Chrome and hangs in this environment
(ChromeHeadlessDidNotFinish). Chrome is not a requirement.

Inter is bundled with open-diagram (text is drawn as outlines).
"""

from __future__ import annotations

from pathlib import Path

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


class DiagramRenderFailure(Exception):
    """Base class. ``failure_class`` is the class name."""

    def __init__(self, message):
        self.failure_class = type(self).__name__
        super().__init__(message)


class OpenDiagramMissing(DiagramRenderFailure):
    pass


class CairoSvgMissing(DiagramRenderFailure):
    pass


class SvgToPngFailed(DiagramRenderFailure):
    pass


class DiagramLayoutFailed(DiagramRenderFailure):
    pass


def require_open_diagram():
    """Import open-diagram, or name the missing dependency."""
    try:
        import open_diagram
        from open_diagram import Card, Diagram, Note, Panel, Status, Theme, Tiles
    except ImportError as exc:
        raise OpenDiagramMissing(
            "open-diagram is required to generate these figures. "
            "Install it with python3 -m pip install -r requirements-dev.txt."
        ) from exc
    return open_diagram, Card, Diagram, Note, Panel, Status, Theme, Tiles


def require_cairosvg():
    """Import cairosvg, or name the missing dependency."""
    try:
        import cairosvg
    except ImportError as exc:
        raise CairoSvgMissing(
            "cairosvg is required to turn the SVG into a PNG. "
            "Chrome is not used (ChromeHeadlessDidNotFinish). "
            "Install cairosvg with python3 -m pip install -r requirements-dev.txt."
        ) from exc
    return cairosvg


def runbook_theme(link_labels=None, statuses=None, **overrides):
    """A Theme in the runbook-copilot palette: light page, Inter, four tones."""
    _, _, _, _, _, Status, Theme, _ = require_open_diagram()
    fields = dict(
        ink=INK,
        muted=MUTED,
        faint=MUTED,
        paper=PAGE,
        line=MUTED,
        panel_fill=PANEL,
        panel_stroke=LINE,
        tile_fill=PANEL,
        tile_stroke=LINE,
        group_fill=SOFT_ORANGE,
        group_stroke=ORANGE,
        note_fill=SOFT_ORANGE,
        note_stroke=ORANGE,
        tag_color=ORANGE,
        lid=0,
        depth=0,
        radius=8,
        margin=48,
        col_gap=56,
        row_gap=36,
        min_gap=20,
    )
    fields.update(overrides)
    theme = Theme(**fields)
    theme.tones.update({
        "default": LINE,
        "neutral": LINE,
        "accent": ORANGE,
        "dark": INK,
        "blue": BLUE,
        "purple": PURPLE,
        "green": GREEN,
        "orange": ORANGE,
    })
    if statuses:
        theme.statuses = statuses
    if link_labels:
        theme.link_labels = link_labels
    return theme


def svg_to_png(svg_path, png_path, scale=2.0):
    """Rasterize an SVG with cairosvg. Never launches Chrome."""
    cairosvg = require_cairosvg()
    svg_path = Path(svg_path)
    png_path = Path(png_path)
    if not svg_path.is_file():
        raise SvgToPngFailed(f"SVG is missing, cannot write PNG: {svg_path}")
    try:
        cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), scale=scale)
    except Exception as exc:
        raise SvgToPngFailed(
            f"cairosvg could not write {png_path}: {type(exc).__name__}: {exc}"
        ) from exc
    if not png_path.is_file() or png_path.stat().st_size < 100:
        raise SvgToPngFailed(f"cairosvg finished without a readable PNG: {png_path}")
    return png_path


def save_diagram(diagram, dest, png=None, scale=2.0, strict=True):
    """Write the open-diagram SVG, and a PNG when the destination is a .png.

    Always calls ``diagram.save(..., png=False)``. A PNG is produced from
    that SVG with cairosvg so Chrome is never launched.
    """
    dest = Path(dest)
    if png is None:
        png = dest.suffix.lower() == ".png"
    stem = dest.with_suffix("")
    svg_path = Path(str(stem) + ".svg")
    png_path = Path(str(stem) + ".png")
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        report = diagram.save(str(stem), png=False, strict=strict)
    except Exception as exc:
        name = type(exc).__name__
        if name == "LayoutError":
            raise DiagramLayoutFailed(str(exc)) from exc
        raise
    if not svg_path.is_file():
        raise DiagramLayoutFailed(f"open-diagram did not write an SVG: {svg_path}")
    written = [svg_path]
    if png:
        svg_to_png(svg_path, png_path, scale=scale)
        written.append(png_path)
    return report, written
