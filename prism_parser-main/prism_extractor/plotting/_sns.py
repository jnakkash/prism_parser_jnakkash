"""Seaborn / Matplotlib plotting backend."""

import math

import matplotlib
matplotlib.use("Agg")  # Headless backend — must precede pyplot import
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from . import _style, theme
from .curves import hue_col


def draw_analysis_table(title, headings, rows):
    fig, ax = plt.subplots(figsize=(max(6, min(14, 1.6 * len(headings))), 1.1 + 0.34 * len(rows)))
    ax.set_axis_off()
    ax.set_title(title, loc="left", parse_math=False)
    table = ax.table(
        cellText=rows, colLabels=headings, cellLoc="left", colLoc="left",
        colColours=["#e6edf7"] * len(headings), bbox=[0, 0, 1, 0.96],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(8)
    for cell in table.get_celld().values():
        cell.get_text().set_parse_math(False)
    return fig


def _title(label, width=38):
    return theme.wrap(theme.safe_text(label), width)


def _title_chars(columns):
    """Characters of a panel title that fit one panel of a ``columns``-wide grid."""
    return max(14, min(38, int(theme.current_profile().figsize[0] / columns * 72 / (plt.rcParams["axes.titlesize"] * 0.62))))


def _scale(ax, xscale, yscale):
    """Set the axis scales. Setting the scale an axis already has would reset its category tick labels."""
    if ax.get_xscale() != xscale:
        ax.set_xscale(xscale)
    if ax.get_yscale() != yscale:
        ax.set_yscale(yscale)


def _marker_area():
    return theme.current_profile().marker_size ** 2


MIN_PANEL_WIDTH = 2.5  # inches: narrower panels cannot hold readable ticks and a wrapped title at the minimum type size
MAX_ROWS = 2  # panel rows per figure; more panels continue on a further figure
PANEL_HEIGHT = 3.4


def _columns(n, n_cols, label_width=0.0):
    """Most panel columns that fit the profile width, each wide enough for its category labels (inches)."""
    need = max(MIN_PANEL_WIDTH, label_width + 0.9)
    return max(1, min(n_cols, n, int(theme.current_profile().figsize[0] // need)))


def _balanced(n, columns):
    """Columns for ``n`` panels so the last row is as full as it can be: 4 panels in 2 x 2, not 3 + 1."""
    return max(1, math.ceil(n / math.ceil(n / columns)))


def _panel_grid(n, nc):
    """A figure of ``n`` panels in ``nc`` columns: the profile width, a height that is never above the width."""
    width, height = theme.current_profile().figsize
    if n == 1:
        return plt.subplots(figsize=(width, height), squeeze=False)
    nr = math.ceil(n / nc)
    return plt.subplots(nr, nc, figsize=(width, min(width, PANEL_HEIGHT * nr + 0.4)), squeeze=False)


def figure(groups, draw_fn, figure_mode, n_cols, colors, xscale="linear", yscale="linear", label_width=0.0, **kw):
    """Dispatch groups to the correct layout, sized by the active theme profile."""
    if not groups:
        return plt.figure()
    profile = theme.current_profile()

    if figure_mode == "separate":
        out = []
        for label, data in groups.items():
            fig, ax = plt.subplots(figsize=profile.figsize)
            draw_fn(ax, data, colors, **kw)
            _scale(ax, xscale, yscale)
            ax.set_title(_title(label))
            out.append(fig)
        return out

    if figure_mode == "single":
        fig, ax = plt.subplots(figsize=profile.figsize)
        for data in groups.values():
            draw_fn(ax, data, colors, **kw)
        _scale(ax, xscale, yscale)
        return fig

    # panel: one panel keeps the profile canvas; more panels share the profile width in at most MAX_ROWS rows, so the
    # canvas never exceeds the profile width and is never taller than wide (Teams card limit), and the type never shrinks.
    widest = _columns(len(groups), n_cols, label_width)
    per_figure = widest * MAX_ROWS
    items = list(groups.items())
    figures = []
    for start in range(0, len(items), per_figure):
        chunk = items[start:start + per_figure]
        nc = _balanced(len(chunk), widest)
        fig, axes = _panel_grid(len(chunk), nc)
        for (label, data), ax in zip(chunk, axes.flat):
            draw_fn(ax, data, colors, **kw)
            _scale(ax, xscale, yscale)
            ax.set_title(_title(label, _title_chars(nc)))
        for ax in axes.flat[len(chunk):]:
            ax.set_visible(False)
        figures.append(fig)
    return figures[0] if len(figures) == 1 else figures


def draw_raw(ax, df: pd.DataFrame, colors: dict):
    hue = hue_col(df)
    pal = _palette(df[hue].unique() if hue else [], colors)
    # One scatter per dataset, in sorted order, so each series is its own artist and can carry its own gid.
    parts = (
        [(name, df.loc[df[hue].eq(name)]) for name in sorted(df[hue].dropna().unique(), key=str)]
        if hue
        else [("Data", df)]
    )
    for name, part in parts:
        part = part.loc[np.isfinite(pd.to_numeric(part["x"], errors="coerce"))
                        & np.isfinite(pd.to_numeric(part["y"], errors="coerce"))]  # as seaborn did: no NaN or inf
        with _style.series(ax, name):
            ax.scatter(part["x"], part["y"], color=pal.get(name, theme.CATEGORICAL[0]), alpha=0.85,
                       s=_marker_area(), label=str(name) if hue else None)
    ax.set_xlabel("x")
    ax.set_ylabel("y")
    if hue and ax.get_legend_handles_labels()[0]:
        ax.legend(title=theme.safe_text(hue))


def draw_summary(ax, df: pd.DataFrame, colors: dict, param: str = "IC50"):
    datasets = df["dataset"].tolist() if "dataset" in df.columns else list(df.index)
    estimates = df["estimate"].tolist()
    cmap = _palette(datasets, colors)
    bar_colors = [cmap.get(d, "#4C72B0") for d in datasets]
    x = list(range(len(datasets)))
    _bars(ax, x, estimates, bar_colors, datasets)
    if "se" in df.columns:
        _errorbars(ax, x, estimates, df["se"].fillna(0).tolist(), datasets)
    theme.set_category_ticks(ax, datasets)
    ax.set_ylabel(param)


def _errorbars(ax, x, estimates, errors, datasets):
    """One error bar per dataset, each tagged with its series (the bars' colour; the marks stay black)."""
    for xi, yi, ei, name in zip(x, estimates, errors, datasets):
        with _style.series(ax, name):
            ax.errorbar([xi], [yi], yerr=[ei], fmt="none", color="black", capsize=3)


def _bars(ax, x, heights, colors, datasets):
    """One bar per dataset, each its own series (the error bars are one shared black mark and stay untagged)."""
    for bar, name in zip(ax.bar(x, heights, color=colors), datasets):
        _style.mark_series([bar], name)


def draw_summary_params(title, df, params, colors, error_bars, n_cols, yscale="linear"):
    """One figure, one subplot per parameter. X-axis = dataset (molecule) names."""
    datasets = df[("info", "dataset")].tolist()
    available = [c[1] for c in df.columns if c[0] == "estimate"]
    show = [p for p in params if p in available] if params else available
    if not show:
        return plt.figure()

    cmap = _palette(datasets, colors)
    bar_colors = [cmap.get(d, "#4C72B0") for d in datasets]
    x = list(range(len(datasets)))

    nc = _balanced(len(show), _columns(len(show), n_cols, len(datasets) * theme.tick_slot(datasets)))
    fig, axes = _panel_grid(len(show), nc)
    fig._prism_context = theme.safe_text(title)  # the analysis name; the main title is drawn by theme.apply_text

    for i, param in enumerate(show):
        ax = axes.flat[i]
        estimates = df[("estimate", param)].tolist()
        _bars(ax, x, estimates, bar_colors, datasets)
        if error_bars and ("se", param) in df.columns:
            _errorbars(ax, x, estimates, df[("se", param)].fillna(0).tolist(), datasets)
        theme.set_category_ticks(ax, datasets)
        ax.set_ylabel(param)
        ax.set_yscale(yscale)

    for ax in axes.flat[len(show) :]:
        ax.set_visible(False)
    return fig


def _palette(datasets, colors: dict) -> dict:
    """Brand colour per dataset by its place among the sorted dataset names, so a filter never recolours the rest."""
    datasets = list(datasets)
    return _style.style_map(datasets, colors, theme.CATEGORICAL, universe=datasets)


def draw_review_xy(ax, data, colors):
    traces, guides, options = data
    ax.set(
        xscale=options["xscale"],
        yscale=options["yscale"],
        xlabel=options["x_label"],
        ylabel=options["y_label"],
    )
    for kind, label, color, markers, rows, key in traces:
        with _style.series(ax, key):
            if kind == "curve":
                ax.plot(rows.x, rows.y, color=color, label=label)
            else:
                ax.scatter(
                    rows.x, rows.y, color=color, marker=markers[0], label=label, s=_marker_area()
                )
    for x, _, ecx, color in guides:
        ax.axvline(x, linestyle=":", color=color, label=f"EC{ecx:g}")
    if options["xlim"] is not None:
        ax.set_xlim(*options["xlim"])
    if options["ylim"] is not None:
        ax.set_ylim(*options["ylim"])
    if traces or guides:
        ax.legend()


def set_review_title(fig, title):
    """Keep the figure-grouping label as context; the main title is drawn by ``theme.apply_text``."""
    fig._prism_context = theme.safe_text(title)


def draw_review_parameters(ax, data, colors, scale="linear"):
    points, ticks, parameter, kind = data
    if not points.empty:
        names = dict(zip(dict.fromkeys(points.category), ticks))  # category -> displayed (series) name
        if kind == "bar":
            for bar, category in zip(
                ax.bar(points.x, points.estimate, width=points.width, color=points.color), points.category
            ):
                _style.mark_series([bar], names[category])
        known = points.dropna(subset=["minus", "plus"])
        for category, group in points.groupby("category", sort=False):
            with _style.series(ax, names[category]):  # every mark of a category is one series
                if kind != "bar":
                    ax.scatter(group.x, group.estimate, color=group.color, zorder=3, s=_marker_area())
                    low, high = group.x.min(), group.x.max()
                    if low == high:
                        low, high = low - 0.12, high + 0.12
                    ax.plot([low, high], [group.estimate.median()] * 2, color="black")
                bars = known.loc[known.category.map(lambda c: c == category)]
                if not bars.empty:
                    ax.errorbar(
                        bars.x.to_numpy(float),
                        bars.estimate.to_numpy(float),
                        yerr=[bars.minus.to_numpy(float), bars.plus.to_numpy(float)],
                        fmt="none",
                        color="black",
                        capsize=3,
                    )
        # One star per flagged fit (SE greater than its estimate), at that fit's own x. Stars of one category are
        # closer than a star is wide, so they step up in three rows (left to right) instead of overlapping.
        flagged = points.loc[points.high_se]
        if scale == "log":  # a point the log axis cannot show has no mark either (an annotation there lands at the origin)
            flagged = flagged.loc[flagged.estimate > 0]
        for _, group in flagged.groupby("category", sort=False):
            for rank, row in enumerate(group.sort_values("x").itertuples(index=False)):
                ax.annotate("*", (row.x, row.estimate), xytext=(0, 4 + 12 * (rank % 3)), textcoords="offset points",
                            ha="center")
    theme.set_category_ticks(ax, ticks)
    ax.set(ylabel=parameter, yscale=scale)


def draw_review_aggregate(ax, data, colors):
    rows, show_raw, show_range, options = data
    ax.set(xlabel=options["x_label"], ylabel=options["y_label"])
    for label, group in rows.groupby("aggregation_group", sort=False):
        group = group.sort_values("x")
        color = colors[label]
        with _style.series(ax, label):
            if show_range:
                ax.fill_between(
                    group.x,
                    group.fit_min,
                    group.fit_max,
                    color=color,
                    alpha=0.18,
                    label=f"{label} member fit range",
                )
            ax.plot(
                group.x, group.fit_mean, color=color, label=f"{label} mean fit predictions"
            )
            if show_raw:
                ax.scatter(
                    group.x,
                    group.raw_mean,
                    color=color,
                    s=_marker_area(),
                    label=f"{label} raw member mean",
                )
    ax.legend()
