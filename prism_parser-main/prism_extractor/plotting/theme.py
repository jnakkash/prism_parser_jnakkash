"""Shared Dualitas figure theme: palette, profiles, scoped styling, titles and layout validation.

Independent of the Teams application so the library, the CLI and the bot's skill renderers all use one look.
"""

from __future__ import annotations

import re
import textwrap
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, fields

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, to_hex, to_rgba  # noqa: E402

DUALITAS = {
    "primary_blue": "#51AEE2", "secondary_blue": "#47A2D4", "yellow": "#F9B104", "orange": "#FFA60D",
    "navy": "#00023D", "white": "#FFFFFF", "black": "#000000",
}
# Brand colors usable for data marks on white; similar pairs also differ by marker and line style.
CATEGORICAL = ("#51AEE2", "#F9B104", "#00023D", "#FFA60D", "#47A2D4", "#000000")
GRID = "#E6E6E6"
THEME_VERSION = "dualitas-1"
SERIES_COLORS = CATEGORICAL + ("#E69F00", "#56B4E9", "#009E73", "#F0E442", "#0072B2", "#D55E00", "#CC79A7")
SERIES_MARKERS = {"circle": "o", "square": "s", "diamond": "D", "triangle up": "^", "triangle down": "v",
                  "cross": "P", "x": "X", "star": "*"}
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
FONT = ["DejaVu Sans"]  # ships with matplotlib: the same glyphs on every machine and in every export
MIN_FONT_PT = 10.0
MAX_TEXT_CHARS = 200


@dataclass(frozen=True)
class Profile:
    name: str
    figsize: tuple
    dpi: int
    title_pt: float
    subtitle_pt: float
    label_pt: float
    tick_pt: float
    legend_pt: float
    annotation_pt: float
    marker_size: float
    line_width: float


# Teams preview: one readable chart per card. Publication: same point sizes on a larger canvas, 300 dpi.
TEAMS = Profile("teams", (8.0, 5.5), 128, 18, 12, 13, 11, 11, 10, 7.0, 2.0)
PUBLICATION = Profile("publication", (10.0, 7.0), 300, 18, 12, 13, 11, 11, 10, 7.0, 1.8)
PROFILES = {"teams": TEAMS, "publication": PUBLICATION}

_PROFILE: ContextVar[Profile] = ContextVar("prism_profile", default=TEAMS)
_SCALE: ContextVar[float] = ContextVar("prism_font_scale", default=1.0)


@dataclass(frozen=True)
class SeriesStyle:
    """Per-series presentation override; ``linewidth`` None keeps the renderer's width. Never a data change."""

    color: str
    marker: str | None  # None keeps the marker the renderer drew
    filled: bool = True
    linewidth: float | None = None


@dataclass
class FigureText:
    title: str | None = None
    subtitle: str | None = None
    caption: str | None = None


def _validate_series(series) -> dict:
    """Every bad input raises ValueError: this is the trust boundary for the Customize card."""
    if not isinstance(series, dict):
        raise ValueError("Series styles are a mapping of series number to style.")
    out = {}
    for key, style in series.items():
        try:
            index = int(key)
            if isinstance(key, bool) or (isinstance(key, float) and key != index) or index < 0:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError(f"Series key {key!r} is not a series number (0, 1, 2, ...).") from None
        if not isinstance(style, SeriesStyle):
            if not isinstance(style, dict):
                raise ValueError(f"Series {index}: the style must be a mapping with color and marker.")
            unknown = set(style) - {"color", "marker", "filled", "linewidth"}
            missing = {"color", "marker"} - set(style)
            if missing or unknown:
                raise ValueError(f"Series {index}: missing {sorted(missing)} unknown {sorted(unknown)} style fields.")
            style = SeriesStyle(**style)
        if not isinstance(style.color, str) or not (style.color in SERIES_COLORS or _HEX.match(style.color)):
            raise ValueError(f"Series colour {style.color!r} is not a palette colour or a #RRGGBB value.")
        if style.marker is not None and (not isinstance(style.marker, str) or style.marker not in SERIES_MARKERS):
            raise ValueError(f"Series marker {style.marker!r} is unknown; use one of {', '.join(SERIES_MARKERS)}.")
        if not isinstance(style.filled, bool):
            raise ValueError(f"Series {index}: filled must be true or false.")
        width = style.linewidth
        if width is not None and (isinstance(width, bool) or not isinstance(width, (int, float))
                                  or not 0.5 <= width <= 6):
            raise ValueError("The series line width is between 0.5 and 6.")
        out[index] = style
    return out


@dataclass
class Presentation:
    """Presentation-only options. They never change a selection or a calculation."""

    profile: str = "teams"
    title: str | None = None
    subtitle: str | None = None
    caption: str | None = None
    legend: str = "right"  # right | below | none
    font_scale: float = 1.0
    xlabel: str | None = None
    ylabel: str | None = None
    xlim: tuple | None = None
    ylim: tuple | None = None
    xscale: str | None = None
    yscale: str | None = None
    one_per: str | None = None
    series: dict | None = None  # {series index: SeriesStyle}

    @classmethod
    def from_args(cls, mapping) -> "Presentation":
        names = {f.name for f in fields(cls)}
        values = {k: v for k, v in dict(mapping or {}).items() if k in names and v is not None}
        if values.get("profile", "teams") not in PROFILES:
            raise ValueError("The export profile is 'teams' or 'publication'.")
        if values.get("legend", "right") not in ("right", "below", "none"):
            raise ValueError("The legend goes 'right', 'below' or 'none'.")
        scale = float(values.get("font_scale", 1.0))
        if not 0.8 <= scale <= 1.6:
            raise ValueError("The font scale is between 0.8 and 1.6.")
        values["font_scale"] = scale
        for key in ("title", "subtitle", "caption", "xlabel", "ylabel"):
            if isinstance(values.get(key), str):
                values[key] = values[key][:MAX_TEXT_CHARS]  # a text option is one line or two, never a document
        if values.get("series") is not None:
            values["series"] = _validate_series(values["series"])
        return cls(**values)

    def text(self, default: FigureText) -> FigureText:
        """User-supplied text wins over the generated default, layer by layer."""
        def pick(user, generated):
            return safe_text(user) if user else generated

        return FigureText(pick(self.title, default.title), pick(self.subtitle, default.subtitle),
                          pick(self.caption, default.caption))


PRESENTATION_KEYS = ("title", "subtitle", "caption", "legend", "font_scale", "xlabel", "ylabel", "xlim", "ylim",
                     "xscale", "yscale", "series")
# Presentation fields each bot figure tool accepts. Panels of the table figures share an X category axis, so they keep
# the X title (xlabel) but not the X scale or limits.
CUSTOMIZE_FIELDS: dict[str, tuple[str, ...]] = {
    "plot_raw": PRESENTATION_KEYS,
    "plot_fitted": PRESENTATION_KEYS,
    "plot_summary": tuple(k for k in PRESENTATION_KEYS if k not in ("xscale", "xlim")),
    "plot_fit_parameters": tuple(k for k in PRESENTATION_KEYS if k not in ("xscale", "xlim")),
    "plot_table": tuple(k for k in PRESENTATION_KEYS if k not in ("xscale", "xlim")),
    "plot_data_table": tuple(k for k in PRESENTATION_KEYS if k != "yscale"),
    "render_table_image": ("title", "subtitle", "font_scale"),
    "render_prism_review": (),
}


def current_profile() -> Profile:
    return _PROFILE.get()


def font_scale() -> float:
    return _SCALE.get()


def pt(value: float) -> float:
    """A size in points for the active profile and font scale, never below the readable minimum."""
    return max(MIN_FONT_PT if value >= MIN_FONT_PT else value, value * _SCALE.get())


@contextmanager
def theme_context(profile: Profile | str = TEAMS, scale: float = 1.0):
    """Scoped Matplotlib styling: nothing global is changed outside the block."""
    prof = PROFILES[profile] if isinstance(profile, str) else profile
    tokens = (_PROFILE.set(prof), _SCALE.set(scale))
    rc = {
        "figure.facecolor": "#FFFFFF", "axes.facecolor": "#FFFFFF", "savefig.facecolor": "#FFFFFF",
        "text.color": DUALITAS["navy"], "axes.labelcolor": DUALITAS["navy"], "axes.edgecolor": DUALITAS["navy"],
        "xtick.color": DUALITAS["navy"], "ytick.color": DUALITAS["navy"],
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
        "axes.spines.top": False, "axes.spines.right": False,
        "font.family": FONT, "font.size": prof.tick_pt * scale,
        "axes.labelsize": prof.label_pt * scale, "axes.titlesize": prof.label_pt * scale,
        "xtick.labelsize": prof.tick_pt * scale, "ytick.labelsize": prof.tick_pt * scale,
        "legend.fontsize": prof.legend_pt * scale, "legend.frameon": False,
        "lines.linewidth": prof.line_width, "lines.markersize": prof.marker_size,
        "axes.prop_cycle": matplotlib.cycler(color=list(CATEGORICAL)),
        "svg.fonttype": "path", "pdf.fonttype": 42, "figure.dpi": prof.dpi,
    }
    try:
        with plt.rc_context(rc):
            yield prof
    finally:
        _SCALE.reset(tokens[1])
        _PROFILE.reset(tokens[0])


_UUID = re.compile(r"\b([0-9a-fA-F]{8})-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")


def safe_text(text) -> str:
    """Literal text for a figure: no mathtext surprises, no control characters, no full UUIDs."""
    text = _UUID.sub(r"\1", str(text if text is not None else ""))
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text.replace("\\$", "$").replace("$", r"\$")


def readable_source(filename: str, limit: int = 48) -> str:
    """A short experiment name from a file name: no extension, UUIDs shortened, long names ellipsized."""
    stem = re.sub(r"\.(prism|pzf|csv|png)$", "", str(filename or ""), flags=re.I)
    stem = _UUID.sub(r"\1", stem).replace("_", " ")
    stem = re.sub(r"\s+", " ", stem).strip()
    return stem if len(stem) <= limit else stem[:limit - 1].rstrip() + "…"


def wrap(text: str, width: int) -> str:
    return "\n".join(textwrap.fill(line, width, break_on_hyphens=False) for line in str(text).split("\n"))


_TOKEN = re.compile(r"[^ /\u00b7)-]*[ /\u00b7)-]|[^ /\u00b7)-]+")


def wrap_words(text: str, width: int) -> str:
    """Wrap at spaces and after ``/``, a middle dot, ``)`` and ``-``; only a token longer than ``width`` is split."""
    lines = []
    for line in str(text).split("\n"):
        current = ""
        for token in _TOKEN.findall(line):
            while len(token.rstrip()) > width:  # a single token longer than the line
                if current:
                    lines.append(current.rstrip())
                    current = ""
                lines.append(token[:width])
                token = token[width:]
            if current and len((current + token).rstrip()) > width:
                lines.append(current.rstrip())
                current = ""
            current += token
        lines.append(current.rstrip())
    return "\n".join(lines)


def sequential_cmap():
    """Perceptual white-to-navy scale for continuous values (not the categorical brand palette)."""
    return LinearSegmentedColormap.from_list("dualitas_seq", ["#FFFFFF", "#51AEE2", "#00023D"])


def diverging_cmap():
    """Blue-white-orange scale centred on zero or a reference."""
    return LinearSegmentedColormap.from_list("dualitas_div", ["#47A2D4", "#FFFFFF", "#FFA60D"])


def _join(*parts, sep=" · "):
    return sep.join(str(p) for p in parts if p not in (None, "", []))


def _names(values):
    values = [str(v) for v in (values if isinstance(values, (list, tuple)) else [values]) if v not in (None, "")]
    return " and ".join([", ".join(values[:-1]), values[-1]]) if len(values) > 2 else " and ".join(values)


def default_text(kind: str, **c) -> FigureText:
    """Generated title, subtitle and caption from verified context only; a missing piece is left out, never invented."""
    readout, param, cat = c.get("readout"), c.get("parameter"), c.get("category")
    sub = c.get("context")
    k = kind
    if k == "raw":
        title = f"{readout} across the concentration range" if readout else "Measurements across the concentration range"
        cap = "Each point is one measured value; no curve is drawn."
    elif k == "fitted":
        title = (f"{readout}: measurements and saved dose-response fits" if readout
                 else "Measurements and saved dose-response fits")
        cap = "Curves are Prism's saved fits, evaluated and not refitted; points are measured values."
    elif k == "fitted_curves":
        title = f"Saved dose-response curves for {readout}" if readout else "Saved dose-response curves"
        cap = "Curves are Prism's saved fits, evaluated and not refitted; raw points are hidden."
    elif k == "fitted_ecx":
        title = "Saved dose-response curves with ECx reference guides"
        pct = c.get("ecx")
        cap = ("Guides mark the concentration giving " + _names([f"EC{p:g}" for p in pct]) + " of the saved model's "
               "range; they are model-derived." if pct else "Guides mark model-derived ECx concentrations.")
    elif k == "summary":
        title = "Saved fit parameters by dataset"
        cap = f"Estimates are Prism's saved values; {c.get('uncertainty_text', 'no uncertainty is shown')}."
    elif k == "summary_multi":
        title = "Saved fit-parameter overview"
        cap = f"Estimates are Prism's saved values; {c.get('uncertainty_text', 'no uncertainty is shown')}."
    elif k == "params_bar":
        title = _join(f"{param} by {cat}" if cat else f"{param}", sep="")
        cap = "Bars are the saved estimates" + (f"; {c['uncertainty_text']}" if c.get("uncertainty_text") else "") + "."
    elif k == "params_jitter":
        title = f"Individual {param} estimates by {cat}" if cat else f"Individual {param} estimates"
        cap = "Each point is one saved fit" + (f"; {c['uncertainty_text']}" if c.get("uncertainty_text") else "") + "."
    elif k == "skill_bar":
        title = f"{param} by {cat}: individual estimates and median"
        cap = "Each point is one saved fit; the grey bar is the median of the shown fits."
    elif k == "skill_jitter":
        title = f"Individual {param} estimates by {cat}"
        cap = "Each point is one saved fit."
    elif k == "aggregate_mean":
        title = "Mean response across confirmed members"
        cap = "Line is the mean prediction over the confirmed members; each physical dataset counts once."
    elif k == "aggregate_range":
        title = "Confirmed member responses and fitted-curve range"
        cap = "Shaded band is the member minimum to maximum, not a confidence interval."
    elif k == "ranking":
        title = f"Molecules ranked by {c.get('metric', param)}"
        cap = None
    elif k == "forest":
        title = f"{param or c.get('metric')} relative to {c['reference']}" if c.get("reference") else \
            f"Saved {param} estimates with intervals"
        cap = c.get("interval_text")
    elif k == "paired":
        title = f"Donor-matched comparison of {_names(c.get('treatments', []))}"
        cap = "Lines join the same donor across treatments; only verified complete pairs are connected."
    elif k == "potency_efficacy":
        title = "Potency and response magnitude by molecule"
        cap = c.get("efficacy_text")
    elif k == "parent":
        title = "Bispecific and parental responses"
        cap = "Observed differences only; no synergy model is applied."
    elif k == "selectivity":
        title = f"{param} in {c.get('population_a')} versus {c.get('population_b')}"
        cap = "Dashed line marks equal values in the two populations."
    elif k == "distribution":
        title = f"Distribution of {c.get('metric', param)} across {c.get('units', 'independent units')}"
        cap = c.get("distribution_text")
    elif k == "heatmap":
        title = f"{c.get('metric')} across {c.get('rows')} and {c.get('columns')}"
        cap = None
    elif k == "reproducibility":
        title = f"{c.get('metric')}: {c.get('run_a')} versus {c.get('run_b')}"
        cap = None
    elif k == "diagnostics":
        title = f"Fit diagnostics for {c['molecule']}" if c.get("molecule") else "Fit diagnostics for the selected fits"
        cap = "Residual = observed minus the saved model's prediction; patterns are descriptive, not a lack-of-fit test."
    elif k == "auc":
        lo, hi, unit = c.get("lower"), c.get("upper"), c.get("units") or ""
        title = _join(f"Response AUC over {lo:g}–{hi:g} {unit}".strip() if lo is not None and hi is not None
                      else "Response AUC over the selected window", sep="")
        cap = (f"Trapezoid rule over {c.get('axis', 'log10 concentration')} on "
               f"{'measured data' if c.get('source', 'measured') == 'measured' else 'the saved model (model-derived)'}.")
    else:
        title, cap = str(c.get("title") or kind), None
    return FigureText(safe_text(title), safe_text(sub) if sub else None, safe_text(cap) if cap else None)


def _chars(fig, size_pt, factor=0.6):
    """Characters per line that fit the figure width (bold text is wider, so it passes a larger factor)."""
    return max(20, int(fig.get_figwidth() * 72 * 0.92 / (size_pt * factor)))


def _legend_entries(fig):
    entries = {}
    for ax in fig.axes:
        handles, labels = ax.get_legend_handles_labels()
        for handle, label in zip(handles, labels):
            if label and not label.startswith("_"):
                entries.setdefault(label, handle)
        legend = ax.get_legend()
        if legend is not None:
            legend.remove()
    for legend in list(fig.legends):
        for handle, text in zip(getattr(legend, "legend_handles", []), legend.get_texts()):
            entries.setdefault(text.get_text(), handle)
        legend.remove()
    for label in [k for k in entries if k.endswith(" (fit)") and k[:-6] in entries]:
        entries[label[:-6]] = (entries[label[:-6]], entries.pop(label))  # one entry shows a series' points and its curve
    return dict(sorted(entries.items()))  # a stable, alphabetical legend whichever panel met a label first


def _tight_compatible(ax) -> bool:
    try:
        return ax.get_subplotspec() is not None and ax.get_gridspec().get_geometry() is not None and             getattr(ax.get_subplotspec(), "get_topmost_subplotspec", None) is not None and             ax.get_gridspec().get_height_ratios() is None
    except Exception:
        return False


TICK_CHARS, TICK_LINES = 16, 3  # a category label: vertical, wrapped at word boundaries, at most three lines


def category_labels(labels) -> list:
    """Category tick labels: literal text wrapped at spaces and punctuation, shortened with an ellipsis after
    ``TICK_LINES`` lines. The full name always stays in the exported table."""
    out = []
    for label in labels:
        lines = wrap_words(safe_text(label), TICK_CHARS).split("\n")
        if len(lines) > TICK_LINES:
            lines = lines[:TICK_LINES]
            lines[-1] = lines[-1][: TICK_CHARS - 1].rstrip() + "\u2026"
        out.append("\n".join(lines))
    return out


def tick_slot(labels, scale: float | None = None) -> float:
    """Inches one category needs along the axis for its vertical label: lines x line height, plus a gap."""
    lines = max((text.count("\n") + 1 for text in category_labels(labels)), default=1)
    size = TEAMS.tick_pt * (font_scale() if scale is None else scale)
    return lines * size * 1.25 / 72 + 0.12


def categories_per_panel(labels, width_in: float, limit: int = 12, scale: float | None = None) -> int:
    """Categories one panel of ``width_in`` can hold without their labels touching (never above ``limit``)."""
    return max(1, min(limit, int((width_in - 0.9) / tick_slot(labels, scale))))


def set_category_ticks(ax, labels) -> None:
    ax.set_xticks(range(len(labels)), category_labels(labels), rotation=90, ha="center")


def tick_text(label, width: int = 18, max_lines: int = 3) -> str:
    """A category tick label: literal text, wrapped, and shortened with an ellipsis after ``max_lines`` lines.

    The full name always stays in the exported table; the axis keeps the type size readable.
    """
    lines = wrap(safe_text(label), width).split("\n")
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: max(1, width - 1)].rstrip() + "…"
    return "\n".join(lines)


def _series_artists(fig) -> dict:
    found = {}
    for ax in fig.axes:
        for art in [*ax.lines, *ax.collections, *ax.patches]:
            gid = art.get_gid() or ""
            if gid.startswith("series:") and gid[7:].isdigit():
                found.setdefault(int(gid[7:]), []).append(art)
    return found


def _hollow(color) -> bool:
    return to_rgba(color)[3] == 0 or to_rgba(color)[:3] == (1.0, 1.0, 1.0)


def _is_cap(line) -> bool:
    return line.get_marker() in ("_", "|")


def _draws_marker(line) -> bool:
    return line.get_marker() not in (None, "None", "", " ")


def apply_series_styles(fig, series: dict) -> None:
    """Restyle every artist tagged ``series:<i>``. Colour reaches all of them; the marker only artists that already
    draw one (error-bar caps and marker-less curves keep theirs). Data and line style never change."""
    from matplotlib.collections import LineCollection, PathCollection
    from matplotlib.lines import Line2D
    from matplotlib.markers import MarkerStyle

    for index, arts in _series_artists(fig).items():
        style = series.get(index)
        if style is None:
            continue
        mark = SERIES_MARKERS.get(style.marker)
        for art in arts:
            if isinstance(art, Line2D):
                art.set_color(style.color)
                if _draws_marker(art) and not _is_cap(art):
                    if mark:
                        art.set_marker(mark)
                    art.set_markeredgecolor(style.color)
                    art.set_markerfacecolor(style.color if style.filled else "white")
                elif _is_cap(art):
                    art.set_markeredgecolor(style.color)
                if style.linewidth is not None and not _is_cap(art):
                    art.set_linewidth(style.linewidth)
            elif isinstance(art, PathCollection):
                if mark:
                    marker = MarkerStyle(mark)
                    art.set_paths([marker.get_path().transformed(marker.get_transform())])
                art.set_edgecolor(style.color)
                art.set_facecolor(style.color if style.filled else "white")
            elif isinstance(art, LineCollection):
                art.set_color(style.color)
            elif hasattr(art, "set_facecolor"):  # bars and bands: face colour only
                art.set_facecolor(style.color)


def _scatter_marker(collection) -> str | None:
    """The SERIES_MARKERS name whose path a scatter draws, or None when it is not one of them (read only)."""
    import numpy as np
    from matplotlib.markers import MarkerStyle

    paths = collection.get_paths()
    if not paths:
        return None
    for name, code in SERIES_MARKERS.items():
        mark = MarkerStyle(code)
        expected = mark.get_path().transformed(mark.get_transform())
        if (paths[0].vertices.shape == expected.vertices.shape
                and np.allclose(paths[0].vertices, expected.vertices, atol=1e-6)):
            return name
    return None


def extract_series(fig) -> list:
    """One record per ``series:<i>`` gid: label, colour, marker, fill, line width and the artist kinds present."""
    from matplotlib.collections import LineCollection, PathCollection
    from matplotlib.lines import Line2D

    def first(current, candidate):
        return current if current is not None else to_hex(candidate).upper()

    reverse = {v: k for k, v in SERIES_MARKERS.items()}
    out = []
    for index, arts in sorted(_series_artists(fig).items()):
        names = [a.get_label() for a in arts]
        names += [c.get_label() for ax in fig.axes for c in ax.containers if any(p in arts for p in c.get_children())]
        label = next((n for n in names if n and not n.startswith("_")), None)
        kinds, marker, filled, width, color = set(), None, True, None, None
        for a in arts:
            if isinstance(a, Line2D) and _is_cap(a):
                kinds.add("errorbar")
                color = first(color, a.get_color())
            elif isinstance(a, Line2D):
                kinds.add("line")
                color = first(color, a.get_color())
                width = a.get_linewidth() if width is None else width  # the first data line, not a cap
                if _draws_marker(a):
                    marker = marker or reverse.get(a.get_marker())
                    filled = not _hollow(a.get_markerfacecolor())
            elif isinstance(a, PathCollection):
                kinds.add("points")
                edge, face = a.get_edgecolor(), a.get_facecolor()
                color = first(color, edge[0] if len(edge) else face[0])
                filled = len(face) > 0 and not _hollow(face[0])
                marker = marker or _scatter_marker(a)
            elif isinstance(a, LineCollection):
                kinds.add("errorbar")
                colors = a.get_color()
                color = first(color, colors[0] if len(colors) else "#000000")
            elif a.__class__.__name__ == "Rectangle":
                kinds.add("bar")
                color = first(color, a.get_facecolor())
            else:
                kinds.add("band")
                fc = a.get_facecolor()
                color = first(color, fc[0] if len(fc) else "#000000")
        out.append({"index": index, "label": label, "color": color, "marker": marker,
                    "filled": filled, "linewidth": width, "kinds": sorted(kinds)})
    return out



def _measure_legend(fig, entries, size_pt, columns, chars) -> float:
    """Height in inches of a legend of ``columns`` columns with labels wrapped to ``chars`` characters."""
    legend = fig.legend(list(entries.values()), [wrap_words(label, chars) for label in entries], loc="lower center",
                        ncol=columns, fontsize=size_pt, frameon=False)
    try:
        return legend.get_window_extent(fig.canvas.get_renderer()).height / fig.dpi
    finally:
        legend.remove()


def _legend_layout(fig, entries, size_pt):
    """Columns, label width (characters) and measured height (inches) of the legend band below the panels.

    Each column count from one to the most that leave a readable label width is measured as drawn; the shortest band
    wins (fewer columns on a tie).
    """
    char = 0.6 * size_pt / 72
    best = None
    for columns in range(1, len(entries) + 1):
        chars = int(((fig.get_figwidth() - 0.3) / columns - 0.45) / char)
        if chars < 20 and columns > 1:
            break
        chars = max(chars, 20)
        height = _measure_legend(fig, entries, size_pt, columns, chars)
        if best is None or height < best[2] - 1e-6:
            best = (columns, chars, height)
    return best


def _legend_plan(fig, entries, legend, size_pt):
    """The placement of a legend and, for one below the panels, the height its band needs.

    A legend to the right moves below when its labels would take more than 45% of the width or its rows would not fit
    the height, so a long list never runs off the page.
    """
    width_in, height_in = fig.get_size_inches()
    longest = max(len(label) for label in entries)
    right_w = longest * size_pt * 0.6 / 72 + 0.6
    right_h = len(entries) * size_pt * 1.5 / 72
    if legend == "right" and right_w <= 0.45 * width_in and right_h <= 0.9 * height_in:
        return "right", 0.0
    return "below", _legend_layout(fig, entries, size_pt)[2] + 0.3


def apply_text(fig, text: FigureText, profile: Profile | None = None, *, legend: str = "right",
               series: dict | None = None) -> None:
    """Draw the main title, subtitle and caption into the figure, place the legend and reserve their space."""
    if series:
        apply_series_styles(fig, series)  # before the legend is collected so it shows the overrides
    prof = profile or current_profile()
    scale = font_scale()
    entries = _legend_entries(fig)
    legend_pt = prof.legend_pt * scale
    legend_h = 0.0
    if entries and legend != "none":
        legend, legend_h = _legend_plan(fig, entries, legend, legend_pt)
        if legend_h:  # a legend below the panels gets its own band: the canvas grows, never past its width
            width, height = fig.get_size_inches()
            fig.set_size_inches(width, min(width, height + legend_h))
    width, height = fig.get_size_inches()
    title_pt, sub_pt, cap_pt = prof.title_pt * scale, prof.subtitle_pt * scale, max(MIN_FONT_PT, prof.annotation_pt * scale)
    top = bottom = right = 0.0
    if text.title:
        wrapped = wrap(text.title, _chars(fig, title_pt, 0.7))
        fig.text(0.5, 1 - 0.12 / height, wrapped, ha="center", va="top", fontsize=title_pt, fontweight="bold",
                 color=DUALITAS["navy"], wrap=False, gid="figure-title")
        top += (wrapped.count("\n") + 1) * title_pt * 1.3 / 72 + 0.18
    if text.subtitle:
        wrapped = wrap(text.subtitle, _chars(fig, sub_pt))
        fig.text(0.5, 1 - (top + 0.02) / height, wrapped, ha="center", va="top", fontsize=sub_pt,
                 color="#44476B", gid="figure-subtitle")
        top += (wrapped.count("\n") + 1) * sub_pt * 1.3 / 72 + 0.08
    if text.caption:
        wrapped = wrap(text.caption, _chars(fig, cap_pt))
        fig.text(0.5, 0.1 / height, wrapped, ha="center", va="bottom", fontsize=cap_pt, color="#44476B",
                 gid="figure-caption")
        bottom += (wrapped.count("\n") + 1) * cap_pt * 1.3 / 72 + 0.22
    if legend == "none":
        entries = {}
    # Constrained layout keeps tick labels, axis labels and the legend inside the page without manual margins; the
    # rectangle excludes the title block above and the caption below.
    # A legend below the panels gets its own band between them and the caption (an "outside" legend would sit on the
    # caption); a legend to the right is placed outside by the layout engine.
    band = legend_h if entries and legend == "below" else 0.0
    fig.set_layout_engine("constrained", rect=(0.0, (bottom + band) / height, 1.0, 1 - (top + bottom + band) / height),
                          w_pad=0.1, h_pad=0.1)
    if entries:
        size = legend_pt
        if legend == "below":
            columns, chars, _ = _legend_layout(fig, entries, size)
            fig.legend(list(entries.values()), [wrap_words(label, chars) for label in entries], loc="lower center",
                       bbox_to_anchor=(0.5, (bottom + 0.05) / height), ncol=columns, fontsize=size, frameon=False)
        else:
            fig.legend(list(entries.values()), list(entries.keys()), loc="outside center right", fontsize=size,
                       frameon=False)


def validate_layout(fig, *, min_font: float = MIN_FONT_PT) -> list:
    """Draw the figure and report clipped or overlapping text, a legend over the data, and fonts that are too small."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    issues, boxes = [], []
    page = fig.bbox
    texts = list(fig.texts) + [t for ax in fig.axes for t in (ax.title, ax.xaxis.label, ax.yaxis.label) if t.get_text()]
    for ax in fig.axes:  # only tick labels inside the axis range are drawn; the rest are matplotlib spares
        if not ax.get_visible():
            continue
        for axis, (low, high) in ((ax.xaxis, sorted(ax.get_xlim())), (ax.yaxis, sorted(ax.get_ylim()))):
            texts += [t for t, loc in zip(axis.get_majorticklabels(), axis.get_majorticklocs())
                      if low <= loc <= high and t.get_visible() and t.get_text()]
    texts += [t for lg in fig.legends for t in lg.get_texts()]
    for text in texts:
        if not text.get_visible() or not text.get_text():
            continue
        box = text.get_window_extent(renderer)
        label = text.get_text()[:30].replace("\n", " ")
        if box.x0 < page.x0 - 1 or box.x1 > page.x1 + 1 or box.y0 < page.y0 - 1 or box.y1 > page.y1 + 1:
            issues.append(f"clipped text: {label!r}")
        if text.get_fontsize() + 1e-6 < min_font and text.get_gid() is None and text not in sum(
                [list(ax.texts) for ax in fig.axes], []):
            issues.append(f"font {text.get_fontsize():.1f} pt below {min_font:g} pt: {label!r}")
        boxes.append((text, box))
    for ax in fig.axes:  # category and numeric tick labels of one axis must not run into each other
        if not ax.get_visible():
            continue
        for axis, name, (low, high) in ((ax.xaxis, "x", sorted(ax.get_xlim())), (ax.yaxis, "y", sorted(ax.get_ylim()))):
            ticks = [t.get_window_extent(renderer) for t, loc in zip(axis.get_majorticklabels(), axis.get_majorticklocs())
                     if low <= loc <= high and t.get_visible() and t.get_text()]
            if any(a.overlaps(b) for i, a in enumerate(ticks) for b in ticks[i + 1:]):
                issues.append(f"overlapping tick labels on the {name} axis")
    for ax in fig.axes:  # annotations placed on the axes must not stack on one another
        notes = [t for t in ax.texts if t.get_visible() and t.get_text()]
        extents = [(t, t.get_window_extent(renderer)) for t in notes]
        for i, (a, ba) in enumerate(extents):
            for b, bb in extents[i + 1:]:
                if ba.overlaps(bb):
                    issues.append(f"overlapping annotations: {a.get_text()[:20]!r} and {b.get_text()[:20]!r}")
    for legend in fig.legends:
        lbox = legend.get_window_extent(renderer)
        if lbox.x0 < page.x0 - 1 or lbox.x1 > page.x1 + 1 or lbox.y0 < page.y0 - 1 or lbox.y1 > page.y1 + 1:
            issues.append("legend extends outside the figure")
        for ax in fig.axes:
            if ax.get_visible() and lbox.overlaps(ax.get_position().transformed(fig.transFigure)):
                issues.append("legend overlaps the plotting area")
                break
    titles = [(t, b) for t, b in boxes if t.get_gid() in ("figure-title", "figure-subtitle")]
    if len(titles) == 2 and titles[0][1].overlaps(titles[1][1]):
        issues.append("title and subtitle overlap")
    return issues
