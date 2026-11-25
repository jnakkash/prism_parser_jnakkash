"""Plot a Prism data table with its linked saved fits, in Dualitas colors."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from itertools import combinations, count
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless: a GUI backend crashes in server threads and where Tk is missing
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd

from prism_extractor.curves import transform_x_sources
from prism_extractor.plotting import _style, theme
from prism_extractor.plotting._review import _documents, prepare_fitted
from prism_extractor.plotting.export import export_figure_set
from prism_extractor.plotting.plotter import _present
from skills.prism_data_table import data_table

# Dualitas brand colors usable for data marks on a white background.
DUALITAS = ("#51AEE2", "#F9B104", "#00023D", "#FFA60D", "#47A2D4", "#000000")
MARKERS = ("o", "s", "D", "^", "v", "P")
NEAR_COLOURS = ((0, 4), (1, 3), (2, 5))  # DUALITAS indexes that look alike: the two blues, yellow/orange, navy/black
# Marker per block of 6 ranks (row) and colour (column), a Latin square: 36 ranks give 36 distinct (colour, marker)
# pairs, and near colours never share a marker in the first 18 ranks.
# 18 is the limit 6 markers allow: by 36 ranks every colour has used every marker.
MARKER_GRID = ((0, 1, 2, 3, 4, 5), (1, 0, 3, 2, 5, 4), (2, 4, 0, 5, 3, 1),
               (3, 2, 5, 4, 1, 0), (4, 5, 1, 0, 2, 3), (5, 3, 4, 1, 0, 2))
REPEAT_NOTE = "Colours and markers repeat after 36 series."
LINES = ("-", "--", ":", "-.")
PANELS_PER_FIGURE = 2  # stacked in one column at the profile width, so type stays readable in Teams
MAX_FIGURES = 6
MAX_CATEGORIES = 12  # more categories than this are split into separately titled panels
MAX_PIXELS = 1600  # longest side; charts are hosted card images, so the 1024 px data-URI limit no longer applies
LINK = ["filename", "sheet_id", "dataset_id"]
DEFAULT_PADDING = 10  # percent of the measured log10 span added on each side of a curve


@dataclass
class RenderResult:
    status: str  # ok | partial | failed
    png_paths: list = field(default_factory=list)
    raw_points: int = 0
    curves: int = 0
    warnings: list = field(default_factory=list)
    counts: str = ""  # what was drawn, when it is not raw points and curves
    builds: list = field(default_factory=list)  # one build(profile) -> Figure per PNG in png_paths, for other profiles

    def message(self):
        counts = self.counts or f"{self.raw_points:,} raw points, {self.curves} saved fit curves."
        lines = [f"**Figure status: {self.status}.** {len(self.png_paths)} PNG, {counts}"]
        lines += [f"- {w}" for w in self.warnings]
        if self.png_paths:
            lines.append("The figure is shown in the chat and is also on the download card as a PNG.")
        if self.status == "failed":
            lines.append("No figure was produced. Do not tell the user a figure is attached.")
        return "\n".join(lines)


def color_map(values, colors=None, registry=None):
    """Stable value → (color, marker, line style).

    ``registry`` ({"order": [...]}, one per color_by field) keeps the order of values across filters, panels,
    renders and restarts: new values are appended and nothing is renumbered. Without it values follow sorted order.
    A value keeps its registry style unless two shown values would get the same or near colours (NEAR_COLOURS); then
    every value of the call is styled by its rank among the shown values, so the series shown together never share a
    (colour, marker) pair below 36 values, however long the session registry is. Near colours also differ by marker.
    """
    supplied = colors or {}
    ordered = sorted(values, key=str)
    if registry is None:
        order = [str(v) for v in ordered]
    else:
        order = registry.setdefault("order", [])
        order.extend(str(v) for v in ordered if str(v) not in order)
    index = {v: order.index(str(v)) for v in ordered}
    shown = [index[v] % 6 for v in ordered]
    alike = {frozenset(pair) for pair in NEAR_COLOURS}
    collide = len(set(shown)) < len(shown) or any(frozenset(p) in alike for p in combinations(shown, 2))
    if collide:  # the whole call switches to ranks among the shown values, in registry order
        index = {v: r for r, v in enumerate(sorted(ordered, key=index.get))}

    def style(r):
        return DUALITAS[r % 6], MARKERS[MARKER_GRID[r // 6 % 6][r % 6]], LINES[(r // 3 + r // 6) % 4]

    return {v: (supplied.get(v, style(index[v])[0]), *style(index[v])[1:]) for v in ordered}


def _note_repeats(text, styles):
    """A default caption says so when more series are shown than have distinct styles."""
    if len(styles) <= 36:
        return text
    return replace(text, caption=" ".join(filter(None, [text.caption, REPEAT_NOTE])))


def _readout_label(part, single):
    """Y axis title of a panel whose tables share one readout: a lone panel keeps its table title without donor and
    operator tokens ("CD4 %Ki67+"), stacked panels name the readout ("Ki67"). Anything else is "Response"."""
    readouts = part.get("derived_marker_or_readout")
    if readouts is None or readouts.isna().any() or readouts.nunique() != 1:
        return "Response"
    if single:
        tokens = {t for column in ("derived_donor_group", "derived_operator") if column in part
                  for value in part[column].dropna().astype(str) for t in value.split("; ") if t.strip()}
        tokens |= {t[2:] for t in tokens if re.fullmatch(r"D0\d{4}", t)}  # D02518 was "2518" in the title
        prefixes = "|".join(map(re.escape, data_table.RULES["donor_prefixes"]))
        titles = set()
        for title in part["table_title"].astype(str).unique():
            stripped = title
            for token in tokens:
                stripped = re.sub(rf"(?<!\w)(?:(?:{prefixes})[ _-]?)?{re.escape(token)}(?!\w)", " ", stripped)
            titles.add(" ".join(stripped.split()) or title)  # never empty: keep the unstripped name
        label = theme.wrap(theme.safe_text(titles.pop()), 28) if len(titles) == 1 else ""
        if label and label.count("\n") < 2:  # 2 lines of 28 characters fit the axis height; longer names the readout
            return label
    return theme.safe_text(readouts.iat[0])


def _presentation(value):
    if value is None:
        return theme.Presentation()
    if isinstance(value, Mapping):
        return theme.Presentation.from_args(value)
    if isinstance(value, theme.Presentation):
        return value
    raise TypeError("presentation must be a theme.Presentation or None.")


def _export(result, builds, out_dir, name, presentation):
    """Write each figure's preview through the shared pipeline and keep its build on the result, so the bot can export
    every other profile. A build without a valid preview is dropped, so ``builds`` and ``png_paths`` stay aligned."""
    issues = []
    for number, build in enumerate(builds, 1):
        report = export_figure_set(build, f"{name}_{number}", out_dir, formats=("png",),
                                   profiles=(presentation.profile,), font_scale=presentation.font_scale)
        if report.ok:
            result.png_paths.append(report.files["preview"])
            result.builds.append(build)
        issues += [f"figure {number}: {issue}" for issue in report.layout_issues.get(presentation.profile, [])]
    if issues:
        result.warnings.append("Layout check: " + "; ".join(issues[:3]) + ".")


def _panel_title(columns, key):
    """Panel title from the panel keys: a file is its short name, everything is literal text."""
    parts = [theme.readable_source(k) if c == "filename" else str(k) for c, k in zip(columns, key)]
    return theme.wrap("\n".join(theme.safe_text(p) for p in parts), 44)


def _select(table, filters):
    rows = table[table["status"].eq("valid")]
    for column, wanted in (filters or {}).items():
        if column not in rows:
            raise ValueError(f"Unknown filter column {column!r}.")
        wanted = wanted if isinstance(wanted, (list, tuple, set)) else [wanted]
        rows = rows[rows[column].astype(str).isin({str(w) for w in wanted})]
    return rows


def _fits(documents, rows, x_padding_pct=DEFAULT_PADDING):
    """Saved curves linked by file, sheet and dataset UID, plus each table's verified X transform."""
    fitted = prepare_fitted(documents, x_padding_pct=x_padding_pct)

    def link(frame):
        return frame.drop(columns=["sheet_id", "filename"], errors="ignore").rename(
            columns={"source_file": "filename", "table_id": "sheet_id"})

    curves, raw = link(fitted.curves), link(fitted.raw)
    # Fits of a plain Transform X result belong to the raw dataset that column was computed from.
    sources, sheet_of, outputs = {}, {}, set()
    for _, document in _documents(documents):
        sources.update(transform_x_sources(document))
        sheet_of.update((uid, t.sheet_id) for t in document.tables.values() for uid in t.dataset_ids)
        outputs.update(t.sheet_id for a in document.analyses.values() if a.metadata.get("x_transform")
                       for t in a.result_tables.values())

    def to_raw(frame, transform=None):
        if frame.empty:
            return frame, 0
        source = frame["dataset_id"].map(sources)
        moved = source.notna()
        frame = frame.assign(dataset_id=source.where(moved, frame["dataset_id"]),
                             sheet_id=source.map(sheet_of).where(moved, frame["sheet_id"]))
        if transform:
            frame.loc[moved, "x_transform"] = transform  # the raw table keeps untransformed concentrations
        stranded = frame["sheet_id"].isin(outputs) & ~moved
        counted = frame.loc[stranded & frame["filename"].isin(set(rows["filename"]))]
        return frame[~stranded], counted.drop_duplicates(LINK).shape[0]

    curves, stranded = to_raw(curves)
    raw, _ = to_raw(raw, "linear")
    transforms = {}
    for key, part in raw.groupby(["filename", "sheet_id"]):
        found = set(part["x_transform"]) - {"unknown"}
        transforms[key] = found.pop() if len(found) == 1 else "mixed" if found else "unknown"
    wanted = rows[LINK].drop_duplicates()
    curves = curves.merge(wanted, on=LINK, how="inner") if not curves.empty else curves
    audit = fitted.audit
    unlinked = (int((audit["table_id"].isna() & audit["source_file"].isin(set(rows["filename"]))).sum())
                if not audit.empty else 0) + stranded
    failed = audit.dropna(subset=["table_id"])
    failed, _ = to_raw(link(failed[failed["fit_reason"].notna()]))
    failed = failed.merge(wanted, on=LINK, how="inner") if not failed.empty else failed
    return curves, transforms, unlinked, failed


def plot(table, documents, out_dir, *, color_by="derived_molecule", panel_by=("filename", "table_title"),
         filters=None, xscale="log", overlay_fits=True, colors=None, name="prism_plot", style_state=None,
         x_padding_pct=DEFAULT_PADDING, presentation=None):
    """Render raw measurements colored by ``color_by``, one panel per ``panel_by`` group.

    ``presentation`` (titles, axis titles, limits, per-series styles) never changes a plotted value. The preview PNGs
    are written here; ``result.builds`` re-render each figure for any other profile.
    """
    presentation = _presentation(presentation)
    xscale = presentation.xscale or xscale
    result = RenderResult("failed")
    panel_by = [panel_by] if isinstance(panel_by, str) else list(panel_by)
    for column in (color_by, *panel_by):
        if column not in table:
            raise ValueError(f"Unknown column {column!r}.")
    rows = _select(table, filters).copy()
    if style_state is not None:  # every category of the table is registered first, so a filter cannot reorder styles
        everything = _select(table, None)
        full = everything[color_by].fillna(everything["Dataset"] if color_by.startswith("derived_") else "(missing)")
        color_map(full.fillna("(missing)").astype(str).unique(), None, style_state.setdefault(color_by, {}))
    if rows.empty:
        result.warnings.append("No valid measurements match the selection.")
        return result
    rows["x"] = pd.to_numeric(rows["x"], errors="coerce").astype(float)
    rows["y"] = pd.to_numeric(rows["y"], errors="coerce").astype(float)
    color = rows[color_by]
    if color_by.startswith("derived_") and color.isna().any():
        # Reversible display default: an unannotated dataset is colored by its own label, not lumped as missing.
        filled = rows.loc[color.isna()].drop_duplicates(LINK).shape[0]
        result.warnings.append(f"{filled} datasets have no {color_by.removeprefix('derived_')} annotation; "
                               "they are colored by their dataset label.")
        color = color.fillna(rows["Dataset"])
    rows["_color"] = color.fillna("(missing)").astype(str)
    styles = color_map(rows["_color"].unique(), colors,
                       style_state.setdefault(color_by, {}) if style_state is not None else None)

    curves, transforms, unlinked, failed = (_fits(documents, rows, x_padding_pct) if overlay_fits
                                            else (pd.DataFrame(columns=LINK), {}, 0, pd.DataFrame()))
    if unlinked:
        result.warnings.append(f"{unlinked} saved fits in these files have no unique linked input dataset "
                               "(for example, fits of a Transform X result rather than the raw table).")
    if not failed.empty:
        reasons = failed["fit_reason"].value_counts()
        result.warnings.append("Overlay unavailable for " + "; ".join(f"{n} fits ({r})" for r, n in reasons.items()))

    # X is a table column, so a verified fit transform applies to every dataset in that table.
    stored = set()
    for (filename, sheet), index in rows.groupby(["filename", "sheet_id"]).groups.items():
        transform = transforms.get((filename, sheet), "unknown")
        if transform == "log10":
            rows.loc[index, "x"] = np.power(10.0, rows.loc[index, "x"])
        elif transform != "linear":
            stored.add((filename, sheet))
    if stored:
        result.warnings.append(f"{len(stored)} tables have no verified X transform; they are drawn on stored X "
                               "in their own panels, without fit curves.")
        if not curves.empty:
            curves = curves[~pd.MultiIndex.from_frame(curves[["filename", "sheet_id"]]).isin(list(stored))]
    if xscale == "log":
        bad = ~(np.isfinite(rows["x"]) & rows["x"].gt(0))
        if bad.any():
            result.warnings.append(f"{int(bad.sum())} points with X ≤ 0 or non-finite are not shown on the log axis.")
            rows = rows[~bad]
    if rows.empty:
        result.warnings.append("No measurements can be drawn on this axis.")
        return result

    colors_by_dataset = rows.drop_duplicates(LINK).set_index(LINK)["_color"]
    measured = rows[rows["x"].gt(0)].groupby(LINK)["x"].agg(["min", "max"])
    extended = x_padding_pct > DEFAULT_PADDING and not curves.empty
    if extended:
        result.warnings.append(f"Curves extended {x_padding_pct:g}% beyond the measured X range; "
                               "the dotted parts are extrapolation.")
    panels = list(rows.groupby(panel_by, sort=True, dropna=False))
    per = 1 if presentation.one_per else PANELS_PER_FIGURE
    if len(panels) > per * MAX_FIGURES:
        result.warnings.append(f"Showing the first {per * MAX_FIGURES} of {len(panels)} panels, {per} per figure so "
                               "the text stays readable in Teams. Filter to see the rest.")
        panels = panels[: per * MAX_FIGURES]
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    groups = [panels[i:i + per] for i in range(0, len(panels), per)]
    kind = "fitted" if not curves.empty else "raw"
    counts = [dict(points=0, curves=0, clipped=0) for _ in groups]

    def make(index, profile):
        chunk = groups[index]
        width, height = profile.figsize
        fig, axes = plt.subplots(len(chunk), 1, figsize=(width, min(height * 0.95, width / len(chunk)) * len(chunk)),
                                 squeeze=False)  # never taller than wide: the Teams card image is at most 1024 px
        count = {"points": 0, "curves": 0, "clipped": 0}
        for ax, (key, part) in zip(axes.flat, chunk):
            key = key if isinstance(key, tuple) else (key,)
            for value, points in part.groupby("_color"):
                color, marker, _ = styles[value]
                points = points[np.isfinite(points["x"]) & np.isfinite(points["y"])]
                if points.empty:
                    continue
                dots = ax.scatter(points["x"], points["y"], s=profile.marker_size ** 2 * 0.7, color=color,
                                  marker=marker, alpha=0.85, edgecolors="none", label=value)
                _style.mark_series([dots], value)
                count["points"] += len(points)
            if not curves.empty:
                for dataset, curve in curves.merge(part[LINK].drop_duplicates(), on=LINK).groupby(
                        [*LINK, "fit_uid"], dropna=False):
                    value = colors_by_dataset.get(tuple(dataset[:3]))
                    if value is None:
                        continue
                    color, _, line = styles[value]
                    width_pt = profile.line_width * 0.8
                    with _style.series(ax, value):
                        if extended and tuple(dataset[:3]) in measured.index:
                            # shortcut: the solid part reaches one sample past the data, so the two parts meet.
                            low, high = measured.loc[tuple(dataset[:3])]
                            inside = curve["x"].between(low, high).to_numpy()
                            near = inside | np.r_[inside[1:], False] | np.r_[False, inside[:-1]]
                            ax.plot(curve["x"], curve["y"], color=color, linestyle=":", linewidth=width_pt * 0.9,
                                    alpha=0.55)
                            ax.plot(curve["x"][near], curve["y"][near], color=color, linestyle=line,
                                    linewidth=width_pt)
                        else:
                            ax.plot(curve["x"], curve["y"], color=color, linestyle=line, linewidth=width_pt)
                    count["curves"] += 1
            # Keep the axis on the measured data, so one runaway saved fit cannot flatten the panel.
            low, high = part["y"].min(), part["y"].max()
            pad = 0.08 * (high - low) or 1.0
            curve_low, curve_high = ax.get_ylim()
            if curve_low < low - pad or curve_high > high + pad:
                count["clipped"] += 1
            ax.set_ylim(low - pad, high + pad)
            is_stored = (part["filename"].iat[0], part["sheet_id"].iat[0]) in stored
            if xscale == "log":
                ax.set_xscale("log")
            ax.set_xlabel("X (as stored; transform unverified)" if is_stored else "Concentration")
            ax.set_ylabel(_readout_label(part, len(chunk) == 1))
            ax.set_title(_panel_title(panel_by, key))
        tables = chunk[0][1]["table_title"] if len(chunk) == 1 and "table_title" in chunk[0][1] else None
        readout = str(tables.iat[0]) if tables is not None and tables.nunique() == 1 else None
        _style.assign_series_gids(fig)
        _present(fig, presentation)
        words = _note_repeats(theme.default_text(kind, readout=readout), styles)
        theme.apply_text(fig, presentation.text(words), profile,
                         legend=presentation.legend, series=presentation.series)
        counts[index] = count
        return fig

    _export(result, [lambda profile, i=i: make(i, profile) for i in range(len(groups))], out_dir, name, presentation)
    result.raw_points = sum(c["points"] for c in counts)
    result.curves = sum(c["curves"] for c in counts)
    clipped = sum(c["clipped"] for c in counts)

    if clipped:
        result.warnings.append(f"In {clipped} panels a saved fit curve runs beyond the measured Y range; "
                               "the axis is kept on the data and the curve is cut off.")
    if not result.png_paths or result.raw_points + result.curves == 0:
        result.status = "failed"
    elif overlay_fits and (result.curves == 0 or not failed.empty or stored):
        result.status = "partial"
        if result.curves == 0:
            result.warnings.append("No saved fit curve could be overlaid; raw points only.")
    else:
        result.status = "ok"
    return result


KINDS = ("jitter", "strip", "box", "bar", "scatter")


def plot_columns(frame, out_dir, *, y, kind="jitter", x="derived_molecule", color_by=None, panel_by="filename",
                 yscale="log", xscale="linear", colors=None, name="prism_table", style_state=None, noun="rows",
                 presentation=None, default_text=None):
    """Draw column ``y`` of ``frame``: one dot per row, one panel per ``panel_by`` value.

    jitter, strip, box and bar put the categories of ``x`` on X; scatter needs a numeric ``x``. The caller has
    already removed the rows the user filtered out and reported them. ``noun`` names a row in the messages.
    ``presentation`` never changes a plotted value; ``default_text`` is the figure text used unless the user supplied
    their own. The preview PNGs are written here and ``result.builds`` re-render each figure for any other profile.
    """
    if kind not in KINDS:
        raise ValueError(f"Unknown chart kind {kind!r}. Use one of: {', '.join(KINDS)}.")
    presentation = _presentation(presentation)
    yscale, xscale = presentation.yscale or yscale, presentation.xscale or xscale
    result = RenderResult("failed")
    scatter = kind == "scatter"
    y, x = data_table.column(frame, y), data_table.column(frame, x)
    color_by = data_table.column(frame, color_by) if color_by else (None if scatter else x)
    panel_by = data_table.column(frame, panel_by) if panel_by else None
    rows = frame.reset_index(drop=True)
    value = pd.to_numeric(rows[y], errors="coerce").astype(float)
    missing = ~np.isfinite(value)
    if missing.any():
        result.warnings.append(f"{int(missing.sum())} hidden: no numeric {y}.")
    rows = rows.assign(_y=value)[~missing]
    if yscale == "log" and (rows["_y"] <= 0).any():
        result.warnings.append(f"{int((rows['_y'] <= 0).sum())} hidden: not positive, so not on a log axis.")
        rows = rows[rows["_y"] > 0]
    if scatter and not rows.empty:
        position = pd.to_numeric(rows[x], errors="coerce").astype(float)
        if not np.isfinite(position).any():
            result.warnings.append(f"A scatter chart needs a numeric X, and {x} is not numeric.")
            return result
        gone = ~np.isfinite(position) | ((position <= 0) if xscale == "log" else False)
        if gone.any():
            result.warnings.append(f"{int(gone.sum())} hidden: no numeric {x}" +
                                   (" above zero." if xscale == "log" else "."))
        rows = rows.assign(_x=position)[~gone]
    if rows.empty:
        result.warnings.append(f"No {y} {noun} match the selection.")
        return result
    label = x.removeprefix("derived_")
    if not scatter:
        unnamed = int(rows[x].isna().sum())
        if unnamed:
            result.warnings.append(f"{unnamed} {noun} have no {label} annotation; "
                                   "they are named by their dataset label.")
        names = rows["Dataset"] if "Dataset" in rows else "(missing)"
        rows = rows.assign(_x=rows[x].fillna(names).astype(str))
    if color_by is None:
        shade = pd.Series("(all)", index=rows.index)
    elif color_by == x and not scatter:
        shade = rows[color_by].fillna(rows["Dataset"] if "Dataset" in rows else "(missing)")
    else:
        shade = rows[color_by].fillna("(missing)")
    rows = rows.assign(_color=shade.astype(str), _panel=rows[panel_by].astype(str) if panel_by else y)
    styles = color_map(rows["_color"].unique(), colors,
                       style_state.setdefault(color_by or "_all", {}) if style_state is not None else None)
    panels = []
    for panel, part in rows.groupby("_panel", sort=True):
        base = theme.readable_source(panel) if panel_by == "filename" else str(panel)
        categories = [] if scatter else sorted(part["_x"].unique())
        cap = theme.categories_per_panel([str(c) for c in categories], theme.TEAMS.figsize[0], MAX_CATEGORIES,
                                         presentation.font_scale)  # what one panel holds without touching labels
        for start in range(0, max(len(categories), 1), cap):  # many categories: separate titled panels
            if len(categories) <= cap:
                panels.append((base, part))
                break
            last = min(start + cap, len(categories))
            panels.append((f"{base} (categories {start + 1}-{last} of {len(categories)})",
                           part[part["_x"].isin(categories[start:last])]))
    per = 1 if presentation.one_per else PANELS_PER_FIGURE
    if len(panels) > per * MAX_FIGURES:
        result.warnings.append(f"Showing the first {per * MAX_FIGURES} of {len(panels)} panels, {per} per figure so "
                               "the text stays readable in Teams. Filter to see the rest.")
        panels = panels[: per * MAX_FIGURES]
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    jitter = np.random.default_rng(0)  # the same picture every time
    spread = {}  # drawn once, in panel order, so every profile build places a point at the same offset
    for number, (_, part) in enumerate(panels):
        for shade, points in part.groupby("_color"):
            spread[number, shade] = (jitter.uniform(-0.18, 0.18, len(points))
                                     if kind in ("jitter", "bar", "box") and len(points) > 1 else 0.0)
    legend = color_by is not None and (scatter or color_by != x)  # coloring by the X categories needs no legend
    grey = {"edgecolor": "#9A9A9A"}
    groups = [list(enumerate(panels))[i:i + per] for i in range(0, len(panels), per)]
    counts = [0] * len(groups)

    if default_text is None:
        if scatter:
            default_text = theme.FigureText(theme.safe_text(f"{y} against {label}"))
        else:
            note = {"bar": "The grey bar is the median of the shown ", "box": "Boxes show the quartiles of the shown "
                    }.get(kind, "")
            default_text = theme.FigureText(
                theme.safe_text(f"{y} by {label}"), None,
                theme.safe_text(f"Each point is one of the shown {noun}." + (f" {note}{noun}." if note else "")))

    def make(index, profile):
        chunk = groups[index]
        width, height = profile.figsize  # categories fold into the profile width; the card image is at most 1024 px
        fig, axes = plt.subplots(len(chunk), 1, figsize=(width, min(height * 0.95, width / len(chunk)) * len(chunk)),
                                 squeeze=False)
        for ax, (number, (title, part)) in zip(axes.flat, chunk):
            if scatter:
                categories, place = [], part["_x"]
            else:
                categories = sorted(part["_x"].unique())
                place = part["_x"].map({c: i for i, c in enumerate(categories)})
            if kind == "bar":
                middle = part.groupby(place)["_y"].median()
                ax.bar(middle.index, middle.values, width=0.6, color="#E6E6E6", zorder=1, **grey)
            elif kind == "box":
                ax.boxplot([part.loc[part["_x"] == c, "_y"] for c in categories], positions=range(len(categories)),
                           widths=0.5, showfliers=False, patch_artist=True, boxprops={"facecolor": "#E6E6E6", **grey},
                           medianprops={"color": "#555555"}, whiskerprops={"color": "#9A9A9A"},
                           capprops={"color": "#9A9A9A"})
            for shade, points in part.groupby("_color"):
                color, marker, _ = styles[shade]
                dots = ax.scatter(place[points.index] + spread[number, shade], points["_y"],
                                  s=profile.marker_size ** 2 * 0.9, color=color, marker=marker, alpha=0.85,
                                  edgecolors="none", zorder=2, label=shade if legend else None)
                _style.mark_series([dots], shade)
            if scatter:
                if xscale == "log":
                    ax.set_xscale("log")
                ax.set_xlabel(label)
            else:
                theme.set_category_ticks(ax, [str(c) for c in categories])
                ax.set_xlim(-0.6, len(categories) - 0.4)
            if yscale == "log":
                ax.set_yscale("log")
            ax.set_ylabel(y)
            ax.set_title(theme.wrap(theme.safe_text(title), 44))
        counts[index] = sum(len(part) for _, (_, part) in chunk)
        _style.assign_series_gids(fig)
        _present(fig, presentation)
        theme.apply_text(fig, presentation.text(_note_repeats(default_text, styles)), profile,
                         legend=presentation.legend if legend else "none", series=presentation.series)
        return fig

    _export(result, [lambda profile, i=i: make(i, profile) for i in range(len(groups))], out_dir, name, presentation)
    result.raw_points = sum(counts)
    how = {"bar": f" (bar = median of the shown {noun})", "box": f" (box = quartiles of the shown {noun})"}.get(kind, "")
    result.counts = (f"{result.raw_points} {noun} shown as {y} {'against' if scatter else 'by'} {label}{how}, "
                     f"{len(panels)} panel{'s' if len(panels) != 1 else ''}.")
    result.status = "ok" if result.png_paths and result.raw_points else "failed"
    return result


def plot_parameters(fits, out_dir, *, parameter="IC50", chart="jitter", x="derived_molecule", color_by=None,
                    panel_by="filename", filters=None, max_relative_se=100, yscale="log", colors=None,
                    name="prism_parameters", style_state=None, presentation=None, outliers=None):
    """Draw one saved fit parameter with categories on X: one dot per fit, one panel per ``panel_by`` value.

    ``fits`` is ``data_table.fit_table``. Fits outside ``max_relative_se`` are hidden and counted by reason.
    """
    param = data_table.parameter_name(fits, parameter)
    group = ["derived_molecule", *([panel_by] if panel_by else [])]  # same molecule, same panel
    rows, hidden = data_table.select_fits(fits, param, filters, max_relative_se, outliers, group)
    words = theme.default_text("skill_bar" if chart == "bar" else "skill_jitter", parameter=param,
                               category=data_table.column(rows, x).removeprefix("derived_"))
    result = plot_columns(rows, out_dir, y=param, kind="bar" if chart == "bar" else "jitter", x=x,
                          color_by=color_by or x, panel_by=panel_by, yscale=yscale, colors=colors, name=name,
                          style_state=style_state, noun="fits", presentation=presentation, default_text=words)
    result.warnings[:0] = [f"{count} hidden: {reason}." for reason, count in hidden.items()]
    if outliers:
        result.warnings.append(data_table.outlier_note(rows, "same molecule, same panel" if panel_by else "same molecule"))
    return result


def table_image(frame, out_dir, *, title, max_rows=40, name="prism_table", presentation=None):
    """Draw a table of text cells as one image. Rows beyond ``max_rows`` are left out and counted."""
    presentation = _presentation(presentation)
    result = RenderResult("failed")
    if frame.empty:
        result.warnings.append("The table has no rows to draw.")
        return result
    shown = frame.head(max_rows).astype(str)
    if len(frame) > max_rows:
        result.warnings.append(f"{len(frame) - max_rows} rows omitted from the image; all rows are in the CSV.")
    width = min(18.0, max(5.0, 1.25 * len(shown.columns) + 1.0))
    height = 0.34 * (len(shown) + 1) + 1.4  # the title block is drawn above the table

    def make(profile):
        fig, ax = plt.subplots(figsize=(width, height))
        ax.axis("off")
        ax.set_xticks([])  # a hidden axis still lists its tick labels to the layout check
        ax.set_yticks([])
        grid = ax.table(cellText=shown.values.tolist(), colLabels=list(shown.columns), loc="upper left",
                        cellLoc="left")
        grid.auto_set_font_size(False)
        grid.set_fontsize(theme.pt(8))
        grid.auto_set_column_width(list(range(len(shown.columns))))
        for (row, _), cell in grid.get_celld().items():
            cell.set_edgecolor("#E6E6E6")
            if row == 0:
                cell.set_facecolor(DUALITAS[2])
                cell.set_text_props(color="white", weight="bold")
            elif row % 2 == 0:
                cell.set_facecolor("#F3F8FC")
        _present(fig, presentation)
        theme.apply_text(fig, presentation.text(theme.default_text("table", title=title)), profile, legend="none")
        return fig

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    _export(result, [make], out_dir, name, presentation)
    result.raw_points = len(shown)
    result.counts = f"{len(shown)} of {len(frame)} rows drawn."
    result.status = "ok" if result.png_paths else "failed"
    return result


def valid_png(path):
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
