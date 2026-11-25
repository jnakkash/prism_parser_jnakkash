"""Build display panels using numeric prepared data."""

import json
from collections import Counter

import numpy as np
import pandas as pd

from . import theme
from ._review import SERIES_KEYS
from ._style import COLORS, MARKERS, require_figure_limit, style_map


def _label(value):
    return "Unknown" if pd.isna(value) else str(value)


def _partition(frame, selector, keys, title_column):
    if selector:
        if selector not in frame:
            raise ValueError(f"Unknown grouping selector {selector!r}.")
        return _named_groups(
            [
                (key, _label(key), group)
                for key, group in frame.groupby(selector, sort=False, dropna=False)
            ]
        )
    if not keys:
        return {"data": frame}
    groups = [
        (key, str(sub[title_column].iloc[0]), sub)
        for key, sub in frame.groupby(keys, sort=False, dropna=False)
    ]
    return _named_groups(groups)


def _first(frame, column):
    value = frame[column].iloc[0] if column in frame and len(frame) else None
    return None if value is None or pd.isna(value) else str(value)


def _origin(group):
    """(table name, source file) of the first row of a group, when it has them."""
    return (_first(group, "table_source"), _first(group, "source_file")) if isinstance(group, pd.DataFrame) else (None, None)


def _disambiguate(items):
    """Readable names for (title, table, source) items. A repeated title gains its table, then its file stem, then a
    running number, so no internal key reaches the figure. A title used once is unchanged."""
    titles = Counter(title for title, _, _ in items)
    shown = [
        theme.safe_text(f"{title} · {table}") if titles[title] > 1 and table and table != title else title
        for title, table, _ in items
    ]
    now = Counter(shown)
    shown = [
        f"{text} · {theme.readable_source(source)}" if titles[title] > 1 and now[text] > 1 and source else text
        for text, (title, _, source) in zip(shown, items)
    ]
    counts, seen = Counter(shown), Counter()
    out = []
    for text in shown:
        if counts[text] > 1:
            seen[text] += 1
            text = f"{text} ({seen[text]})"
        out.append(text)
    return out


def _named_groups(groups, info=None):
    """Panel title per group. ``info`` maps a group key to (table, source) when the group is not a data frame."""
    names = _disambiguate(
        [(title, *(info[key] if info and key in info else _origin(group))) for key, title, group in groups]
    )
    output = {}
    for (_, _, group), label in zip(groups, names):
        while label in output:
            label += " (distinct group)"
        output[label] = group
    return output


def _framed(label, key):
    return f"{label} {json.dumps(key, default=str, ensure_ascii=False, separators=(',', ':'))}"


def _readable_labels(rows, labels, series_labels):
    """Legend text per series: a name used by several series gets its table, then its file, never the internal key."""
    first = rows.drop_duplicates("series_key").reset_index(drop=True)
    position = {key: i for i, key in enumerate(first.series_key)}
    items = [
        (label, _first(first.iloc[[position[key]]], "table_source"), _first(first.iloc[[position[key]]], "source_file"))
        for key, label in labels.items()
    ]
    return dict(zip((key for key, _ in labels.items()), _disambiguate(items)))


def _series_keys(frame, keys):
    values = frame[list(keys)].astype(object)
    return list(values.where(values.notna(), None).itertuples(index=False, name=None))


def xy_figures(
    plotter,
    frame,
    *,
    curves=None,
    guides=None,
    default_keys=(),
    title_column="dataset",
    xlim=None,
    ylim=None,
    show_raw=True,
    fitted=False,
):
    backend = plotter._backend()
    # Hidden raw points still count for colours and labels, so hiding or filtering never recolours a series.
    raw_n = len(frame) if frame is not None else 0
    frames = [piece for piece in (frame, curves) if piece is not None and not piece.empty]
    if not frames or (not show_raw and (curves is None or curves.empty)):
        return None
    rows = pd.concat(frames, ignore_index=True)
    if not {"x", "y"} <= set(rows.columns):
        raise ValueError("An XY data frame with X and Y observations is required.")
    if "dataset" not in rows:
        rows["dataset"] = "Data"
    identity_keys = [
        key for key in (*SERIES_KEYS, "dataset", "table_source") if key in rows
    ]
    rows["series_key"] = _series_keys(rows, identity_keys)
    rows["trace_kind"] = ["raw"] * raw_n + ["curve"] * (len(rows) - raw_n)
    labels = (
        rows.drop_duplicates("series_key")
        .set_index("series_key")["dataset"]
        .map(_label)
    )
    # Repeated names are display labels. Only scoped keys identify their series.
    label_counts = Counter(labels)
    series_labels = {
        key: _framed(label, key) if label_counts[label] > 1 else label
        for key, label in labels.items()
    }
    display_labels = _readable_labels(rows, labels, series_labels)
    for selector in (plotter.color_by, plotter.shape_by):
        if selector and selector not in rows:
            raise ValueError(f"Unknown grouping selector {selector!r}.")
    rows["color_key"] = (
        rows[plotter.color_by].map(_label)
        if plotter.color_by
        else rows.series_key.map(series_labels)
    )
    # Without a shape selector the marker follows the colour, so similar brand colours differ by marker too.
    rows["shape_key"] = (
        rows[plotter.shape_by].map(_label) if plotter.shape_by else rows.color_key
    )
    colors = style_map(rows.color_key, plotter.colors, COLORS, universe=rows.color_key)
    if not plotter.color_by:
        for key, label in labels.items():
            if label in plotter.colors:
                colors[series_labels[key]] = plotter.colors[label]
    shapes = style_map(rows.shape_key, plotter.shapes, tuple(MARKERS), universe=rows.shape_key,
                       stagger=not plotter.shape_by)  # the marker follows the colour: shift it each cycle
    if any(shape not in MARKERS for shape in shapes.values()):
        raise ValueError(f"Choose marker shapes from {', '.join(MARKERS)}.")
    if not show_raw:
        rows = rows.iloc[raw_n:]
    splits = _partition(rows, plotter.figure_by, (), title_column)
    panels = {
        name: _partition(part, plotter.panel_by, default_keys, title_column)
        for name, part in splits.items()
    }
    mode = "panel" if plotter.panel_by else plotter.figure_mode
    count = sum(len(part) if mode == "separate" else 1 for part in panels.values())
    require_figure_limit(count, plotter.max_figures)
    guide_data = guides if guides is not None else pd.DataFrame()
    options = {
        "x_label": plotter.x_label or ("Concentration" if fitted else "x"),
        "y_label": plotter.y_label or "y",
        "xlim": xlim,
        "ylim": ylim,
        "xscale": plotter.xscale,
        "yscale": plotter.yscale,
    }
    figures = []
    for name, part in panels.items():
        formatted = {}
        for label, panel in part.items():
            traces = []
            for (key, kind, color, shape), sub in panel.groupby(
                ["series_key", "trace_kind", "color_key", "shape_key"],
                sort=False,
            ):
                title = display_labels[key] + (" (fit)" if kind == "curve" else "")
                traces.append(
                    (kind, title, colors[color], MARKERS[shapes[shape]], sub, series_labels[key])
                )
            panel_guides = []
            if not guide_data.empty:
                keys = set(panel.series_key)
                for key, row in zip(
                    _series_keys(guide_data, identity_keys),
                    guide_data.to_dict("records"),
                ):
                    if key in keys:
                        color_key = (
                            _label(row[plotter.color_by])
                            if plotter.color_by
                            else series_labels[key]
                        )
                        panel_guides.append(
                            (row["x"], row["y"], row["ecx"], colors[color_key])
                        )
            title = (
                f"{name} | {label}"
                if plotter.figure_by and len(part) > 1
                else (name if plotter.figure_by else label)
            )
            formatted[title] = (traces, panel_guides, options)
        result = backend.figure(
            formatted,
            backend.draw_review_xy,
            mode,
            plotter.n_cols,
            {},
            xscale=plotter.xscale,
            yscale=plotter.yscale,
        )
        for fig in result if isinstance(result, list) else [result]:
            if plotter.figure_by and mode != "separate":
                backend.set_review_title(fig, name)
            figures.append(fig)
    return figures if plotter.figure_by or mode == "separate" or len(figures) > 1 else figures[0]


def _categories(frame, category, separate_datasets):
    """Category of each row and the unique display label of every category."""
    labels = frame[category].map(_label)
    if not separate_datasets:
        return labels, {label: label for label in labels}
    categories = pd.Series(_series_keys(frame, SERIES_KEYS), index=frame.index)
    unique_labels = dict(zip(categories, labels))
    rows_of = {}
    for position, key in enumerate(categories):
        rows_of.setdefault(key, position)  # the first row of each category
    info = {  # (table, source file) of each category, for readable names
        key: (_first(frame.iloc[[rows_of[key]]], "table_source"), _first(frame.iloc[[rows_of[key]]], "source_file"))
        for key in unique_labels
    }
    framed = _named_groups([(key, label, key) for key, label in unique_labels.items()], info)
    return categories, {key: label for label, key in framed.items()}


def parameter_panels(
    frame, params, category, kind, uncertainty, colors, *, separate_datasets, universe=None
):
    """Panels of saved parameter estimates. ``universe`` is the unfiltered frame that fixes each category's colour."""
    available = [
        name.removeprefix("estimate.") for name in frame if name.startswith("estimate.")
    ]
    names = available if params is None else list(params)
    missing = set(names) - set(available)
    if missing:
        raise ValueError(f"Saved parameters not found: {sorted(missing)}.")
    if len(set(names)) != len(names):
        raise ValueError("Select each parameter at most once.")
    if category not in frame:
        raise ValueError(f"Unknown summary category {category!r}.")
    categories, display_labels = _categories(frame, category, separate_datasets)
    _, all_labels = _categories(frame if universe is None else universe, category, separate_datasets)
    all_labels = {**display_labels, **all_labels}  # a category absent from the universe still gets a colour
    palette = style_map(all_labels.values(), colors, COLORS, universe=all_labels.values())
    swatches = {key: palette[all_labels[key]] for key in display_labels}
    panels = {}
    for parameter in names:
        estimate = frame[f"estimate.{parameter}"]
        se = frame.get(f"se.{parameter}", pd.Series(np.nan, index=frame.index))
        lower = frame.get(f"ci.{parameter}_lower", pd.Series(np.nan, index=frame.index))
        upper = frame.get(f"ci.{parameter}_upper", pd.Series(np.nan, index=frame.index))
        points = (
            pd.DataFrame(
                {
                    "category": categories,
                    "estimate": estimate,
                    "high_se": se.gt(estimate.abs()),
                    "se": se,
                    "lower": lower,
                    "upper": upper,
                }
            )
            .loc[np.isfinite(pd.to_numeric(estimate, errors="coerce"))]
            .copy()
        )
        groups = list(points.groupby("category", sort=False))
        ticks = []
        for pos, (key, group) in enumerate(groups):
            ticks.append(display_labels[key])
            spread = (
                np.linspace(-0.24, 0.24, len(group))
                if len(group) > 1
                else np.array([0.0])
            )
            points.loc[group.index, "x"] = pos + spread
            points.loc[group.index, "width"] = (
                0.7 if len(group) == 1 else 0.45 / len(group)
            )
        points["color"] = points.category.map(swatches)
        if uncertainty == "ci":
            minus, plus = points.estimate - points.lower, points.upper - points.estimate
        elif uncertainty == "se":
            minus = plus = points.se
        else:
            minus = plus = np.nan
        points = points.assign(minus=minus, plus=plus)
        for col in ("minus", "plus"):
            points[col] = points[col].where(
                np.isfinite(points[col]) & points[col].ge(0)
            )
        order = [key for key, _ in groups]
        parts = _category_parts(ticks)
        for first, last in parts:
            shown = points.loc[points.category.isin(order[first:last])].copy()
            shown["x"] = shown["x"] - first
            title = parameter if len(parts) == 1 else f"{parameter} (categories {first + 1}-{last} of {len(order)})"
            panels[title] = (shown, ticks[first:last], parameter, kind)
    return panels


MAX_CATEGORIES = 12  # more categories than this are split into separately titled panels (as the skill renderers do)


def _category_parts(ticks):
    """Slices of the categories that one profile-wide panel holds: [(first, last), ...] as half-open index pairs."""
    cap = theme.categories_per_panel(ticks, theme.TEAMS.figsize[0], MAX_CATEGORIES)
    size = -(-len(ticks) // max(1, -(-len(ticks) // cap)))  # even slices: 12 in two panels of 6, not 10 and 2
    return [(start, min(start + size, len(ticks))) for start in range(0, max(len(ticks), 1), size)]
