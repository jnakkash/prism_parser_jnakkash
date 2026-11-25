"""One export pipeline for every scientific figure: Teams preview, full-resolution PNG, SVG and PDF.

A figure is described by a ``build(profile) -> Figure`` function. The Teams preview and the publication files are two
layouts of the same data, so higher resolution never substitutes for a readable layout.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.collections import LineCollection, PathCollection, PolyCollection  # noqa: E402

from . import theme  # noqa: E402

FORMATS = ("png", "svg", "pdf")
CARD_MAX_PX = 1024  # Teams card images are at most 1024 x 1024 px


def valid_png(path) -> bool:
    """The file exists, is nonempty and decodes as an image."""
    from PIL import Image

    try:
        if Path(path).stat().st_size == 0:
            return False
        with Image.open(path) as image:
            image.verify()
        return True
    except (OSError, SyntaxError, ValueError):
        return False


def valid_svg(path) -> bool:
    """An SVG written by matplotlib: an <svg> root that is closed. Plain text check, no XML parsing."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="strict")
    except (OSError, UnicodeDecodeError):
        return False
    return "<svg" in text[:2000] and text.rstrip().endswith("</svg>")


def valid_pdf(path) -> bool:
    try:
        data = Path(path).read_bytes()
    except OSError:
        return False
    return data.startswith(b"%PDF-") and b"%%EOF" in data[-1024:]


_VALID = {"png": lambda p: valid_png(p), "svg": lambda p: valid_svg(p), "pdf": lambda p: valid_pdf(p)}


@dataclass
class ExportReport:
    files: dict = field(default_factory=dict)  # role -> Path: preview, full, svg, pdf
    status: dict = field(default_factory=dict)  # role -> "ok" or the reason it is missing
    dimensions: dict = field(default_factory=dict)  # role -> (width_px, height_px) for PNGs, (inches) for vectors
    layout_issues: dict = field(default_factory=dict)  # profile -> remaining layout issues after one retry
    profiles: dict = field(default_factory=dict)  # role -> profile name

    @property
    def ok(self) -> bool:
        return bool(self.files.get("preview")) and self.status.get("preview") == "ok"


def _build(build, profile_name, scale):
    with theme.theme_context(profile_name, scale) as profile:
        fig = build(profile)
        issues = theme.validate_layout(fig)
        if issues:  # one retry: a larger canvas with the same type sizes, never smaller text
            width, height = fig.get_size_inches()
            fig.set_size_inches(width * 1.2, height * 1.2)
            issues = theme.validate_layout(fig)
        return fig, issues, profile


def _fit_dpi(fig, profile, card_px) -> int:
    """The profile dpi, lowered only when a canvas grown for many panels would leave its box: the Teams card limit
    for a preview, the profile's own pixel size for a full PNG."""
    width, height = fig.get_size_inches()
    box = (card_px, card_px) if card_px else (profile.figsize[0] * profile.dpi, profile.figsize[1] * profile.dpi)
    return int(min(profile.dpi, box[0] / width, box[1] / height))


def _write(fig, path: Path, fmt: str, dpi: int):
    path.unlink(missing_ok=True)
    fig.savefig(path, format=fmt, dpi=dpi if fmt == "png" else None, facecolor="white")
    return _VALID[fmt](path)


def export_figure_set(build: Callable, stem: str, folder, *, formats: Iterable[str] = FORMATS,
                      profiles: tuple = ("teams", "publication"), font_scale: float = 1.0,
                      collect: Callable | None = None) -> ExportReport:
    """Write ``<stem>.png`` (Teams preview) and, from the publication layout, ``<stem>_full.png``, ``.svg``, ``.pdf``.

    Each file is validated; a failed format is reported and the others are kept. Layout issues that survive the retry
    are recorded, never hidden. ``collect(fig)`` sees the preview figure once, before it is closed.
    """
    formats = tuple(dict.fromkeys(formats))
    unknown = set(formats) - set(FORMATS)
    if unknown:
        raise ValueError(f"Unknown export format {sorted(unknown)}; use png, svg or pdf.")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    report = ExportReport()
    wanted = []  # (role, profile name, format, path)
    if "png" in formats:
        wanted.append(("preview", profiles[0], "png", folder / f"{stem}.png"))
    detail = profiles[-1]
    if "png" in formats and len(profiles) > 1:
        wanted.append(("full", detail, "png", folder / f"{stem}_full.png"))
    wanted += [(fmt, detail, fmt, folder / f"{stem}.{fmt}") for fmt in formats if fmt in ("svg", "pdf")]
    figures = {}
    try:
        for role, profile_name, fmt, path in wanted:
            if profile_name not in figures:
                figures[profile_name] = _build(build, profile_name, font_scale)
                report.layout_issues[profile_name] = figures[profile_name][1]
            fig, _, profile = figures[profile_name]
            try:
                with theme.theme_context(profile, font_scale):
                    dpi = _fit_dpi(fig, profile, CARD_MAX_PX if role == "preview" and profile.name == "teams" else None)
                    ok = _write(fig, path, fmt, dpi)
            except Exception as exc:  # a vector failure must not lose the PNG
                report.status[role] = f"failed ({type(exc).__name__})"
                path.unlink(missing_ok=True)
                continue
            if ok:
                report.files[role], report.status[role], report.profiles[role] = path, "ok", profile_name
                if fmt == "png":
                    from PIL import Image

                    with Image.open(path) as image:
                        report.dimensions[role] = image.size
                else:
                    report.dimensions[role] = tuple(round(v, 2) for v in fig.get_size_inches())
            else:
                report.status[role] = "invalid file"
                path.unlink(missing_ok=True)
        if collect and figures:
            collect(next(iter(figures.values()))[0])
    finally:
        for fig, _, _ in figures.values():
            plt.close(fig)
    return report


def _num(values, exact=False):
    """Floats to 12 significant digits (the snapshot form; ``exact`` keeps full float64); NaN and masked entries
    become None so JSON round-trips equal."""
    array = np.ma.filled(np.ma.asarray(values, dtype=float), np.nan)
    flat = [None if np.isnan(v) else float(v if exact else f"{v:.12g}") for v in array.ravel()]
    return {"shape": list(array.shape), "values": flat}


def figure_data(fig, exact=False) -> dict:
    """Drawn arrays per axes (in figure order) and artist type. Colours, fonts, positions and text are excluded,
    except table cell text, which is the only way a table image holds its numbers."""
    axes = []
    for ax in fig.axes:
        item = {"xscale": ax.get_xscale(), "yscale": ax.get_yscale(),
                "Line2D": [_num(np.column_stack([np.asarray(l.get_xdata(), float), np.asarray(l.get_ydata(), float)]), exact)
                           for l in ax.lines],
                "PathCollection": [], "PolyCollection": [], "LineCollection": [],
                "Rectangle": [_num([p.get_x(), p.get_y(), p.get_width(), p.get_height()], exact) for p in ax.patches
                              if p.__class__.__name__ == "Rectangle"],
                "Table": [[c.get_text().get_text() for _, c in sorted(t.get_celld().items())] for t in ax.tables]}
        for c in ax.collections:
            if isinstance(c, PathCollection):
                item["PathCollection"].append(_num(c.get_offsets(), exact))
            elif isinstance(c, PolyCollection):
                item["PolyCollection"].append([_num(p.vertices, exact) for p in c.get_paths()])
            elif isinstance(c, LineCollection):
                item["LineCollection"].append([_num(s, exact) for s in c.get_segments()])
        axes.append(item)
    return {"axes": axes}


_COLUMNS = ["axes", "artist", "item", "point", "x", "y", "width", "height", "text"]


def plotted_data_frame(fig) -> pd.DataFrame:
    """The numbers a figure draws as one long table (one row per point, rectangle or table cell). It is built from
    ``figure_data`` at full float64 precision, so titles, labels, fonts, colours and legends can never change it."""
    rows = []

    def points(axis, artist, item, packed):
        shape, values = packed["shape"], packed["values"]
        width = shape[-1] if len(shape) > 1 else len(values)
        for point, start in enumerate(range(0, len(values), width or 1)):
            xy = values[start:start + width]
            if artist == "Rectangle":
                rows.append((axis, artist, item, point, *xy))
            else:
                rows.append((axis, artist, item, point, *xy[:2], None, None, None))

    for number, ax in enumerate(figure_data(fig, exact=True)["axes"]):
        for artist in ("Line2D", "PathCollection", "Rectangle"):
            for item, packed in enumerate(ax[artist]):
                points(number, artist, item, packed)
        for artist in ("PolyCollection", "LineCollection"):
            for item, group in enumerate(ax[artist]):
                for part, packed in enumerate(group):
                    points(number, artist, f"{item}.{part}", packed)
        for item, cells in enumerate(ax["Table"]):
            rows += [(number, "Table", item, point, None, None, None, None, text) for point, text in enumerate(cells)]
    rows = [(*r, *([None] * (len(_COLUMNS) - len(r)))) for r in rows]
    return pd.DataFrame(rows, columns=_COLUMNS)
