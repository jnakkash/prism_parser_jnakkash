"""Main plotter class — backend-agnostic data preparation and dispatch."""

from __future__ import annotations

import functools
import inspect
from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Dict, List, Literal, Optional, Union

import pandas as pd

from ..models.containers import AnalysisModel, PrismDoc, TableModel
from ..models.parsers import DocumentMeta
from . import _review, _views, theme
from ._style import (
    COLORS,
    MAX_FIGURES,
    MAX_QUERY_POINTS,
    assign_series_gids,
    require_figure_limit,
    style_map,
)
from .aggregation import AggregationReport
from .curves import hue_col
from .grouping import GroupResolver
from .quality import FitFilter

Backend = Literal["seaborn", "matplotlib"]
FigureMode = Literal["single", "panel", "separate"]
GroupBy = Literal["table", "analysis", "prism_source"]
RESULT_PREVIEW_ROWS = 12
RESULT_PREVIEW_COLUMNS = 8


@dataclass(frozen=True)
class SavedResultSheet:
    source_file: str
    analysis_id: str
    analysis: str
    sheet_id: str
    name: str
    data: pd.DataFrame
    analysis_source: str
    origin: tuple[int, ...]
    result_view_id: str | None


_INSIDE: ContextVar[bool] = ContextVar("prism_themed_call", default=False)


def _uncertainty_text(uncertainty, shown=True) -> str:
    if not shown or uncertainty == "none":
        return "no uncertainty is shown"
    return {
        "se": "error bars are Prism's saved standard errors (SE)",
        "ci": "error bars are Prism's saved confidence intervals (CI, level as saved)",
    }[uncertainty]


def _visible(figure):
    return [ax for ax in figure.axes if ax.get_visible()]


def _text_kind(name, owner, a, figures):
    """(kind, context) for the title system, from what the call actually drew."""
    axes = _visible(figures[0])
    single_title = (
        axes[0].get_title().replace(chr(10), " ") if len(figures) == 1 and len(axes) == 1 else None
    )
    if name == "plot_raw":
        return "raw", {"readout": single_title}
    if name == "plot_fitted":
        ecx = a.get("ecx")
        if ecx is not None:
            return "fitted_ecx", {"readout": single_title, "ecx": list(ecx) if hasattr(ecx, "__iter__") else [ecx]}
        return ("fitted" if a.get("show_raw", True) else "fitted_curves"), {"readout": single_title}
    if name == "plot_prepared_fitted":
        guides = a["data"].guides
        if not guides.empty:
            return "fitted_ecx", {"readout": single_title, "ecx": sorted(set(guides["ecx"]))}
        return ("fitted" if a.get("show_raw", True) else "fitted_curves"), {"readout": single_title}
    if name == "plot_aggregated":
        return ("aggregate_range" if a.get("fit_display") == "range" else "aggregate_mean"), {}
    kind = a.get("kind")
    text = _uncertainty_text(a.get("uncertainty", "se"), a.get("error_bars", True))
    if kind is None:
        multi = sum(len(_visible(f)) for f in figures) > 1
        return ("summary_multi" if multi else "summary"), {"uncertainty_text": text}
    parameters = [ax.get_ylabel() for f in figures for ax in _visible(f)]
    parameter = parameters[0] if len(set(parameters)) == 1 else "saved parameters"
    category = a.get("category_by") or (owner.color_by if owner.color_by else "dataset")
    return ("params_bar" if kind == "bar" else "params_jitter"), {
        "parameter": parameter,
        "category": str(category).removeprefix("derived_"),
        "uncertainty_text": text,
    }


def _present(fig, presentation):
    """Axis-title, scale and limit overrides. A limit is only ever set by an explicit override (never clamped)."""
    for ax in _visible(fig):
        if presentation.xlabel:
            ax.set_xlabel(theme.safe_text(presentation.xlabel))
        if presentation.ylabel:
            ax.set_ylabel(theme.safe_text(presentation.ylabel))
        for axis, scale, lim in (("x", presentation.xscale, presentation.xlim),
                                 ("y", presentation.yscale, presentation.ylim)):
            if scale:
                getattr(ax, f"set_{axis}scale")(scale)
            if lim is not None:
                _review.validate_bounds(tuple(lim), axis.upper(), getattr(ax, f"get_{axis}scale")())
                getattr(ax, f"set_{axis}lim")(*lim)


def _themed(method):
    """Run a plot method inside the Dualitas theme and finish its figures: series tags, presentation overrides,
    title, subtitle, caption and legend. ``presentation=None`` is the default themed figure; the signature and the
    plotted data are otherwise unchanged."""
    name, signature = method.__name__, inspect.signature(method)

    @functools.wraps(method)
    def run(self, *args, presentation=None, **kw):
        if _INSIDE.get():  # plot_fitted calls plot_prepared_fitted: the outer call finishes the figures once
            return method(self, *args, **kw)
        if presentation is None:  # no options: the profile of the surrounding theme context (teams by default)
            presentation = theme.Presentation(profile=theme.current_profile().name)
        elif isinstance(presentation, Mapping):
            presentation = theme.Presentation.from_args(
                {"profile": theme.current_profile().name, **presentation})
        elif not isinstance(presentation, theme.Presentation):
            raise TypeError("presentation must be a theme.Presentation or None.")
        token = _INSIDE.set(True)
        try:
            with theme.theme_context(presentation.profile, presentation.font_scale):
                result = method(self, *args, **kw)
                figures = (
                    [result]
                    if hasattr(result, "savefig")
                    else [f for f in result if hasattr(f, "savefig")]
                    if isinstance(result, list)
                    else []
                )
                if not figures:
                    return result  # a numeric frame, or nothing to draw
                bound = signature.bind(self, *args, **kw)
                bound.apply_defaults()
                kind, context = _text_kind(name, self, bound.arguments, figures)
                for fig in figures:
                    default = theme.default_text(kind, **{**context, "context": getattr(fig, "_prism_context", None)})
                    words = presentation.text(default)
                    axes = _visible(fig)
                    if len(axes) == 1 and axes[0].get_title():  # one panel: its title would only repeat the main one
                        if axes[0].get_title().replace(chr(10), " ").lower() in (words.title or "").lower():
                            axes[0].set_title("")
                    assign_series_gids(fig)
                    _present(fig, presentation)
                    theme.apply_text(fig, words, legend=presentation.legend, series=presentation.series)
                return result
        finally:
            _INSIDE.reset(token)

    return run


class PrismPlotter:
    """Plot Prism data with seaborn/matplotlib (PNG-ready figures).

    Args:
        backend: ``"seaborn"`` (``"matplotlib"`` is the same renderer).
        figure_mode: ``"single"`` | ``"panel"`` | ``"separate"``.
        group_by: How to partition data — ``"table"`` | ``"analysis"`` | ``"prism_source"``.
        colors: Optional ``{dataset_name: color}`` mapping.
        n_cols: Subplot columns in panel mode.
    """

    def __init__(
        self,
        backend: Backend = "seaborn",
        figure_mode: FigureMode = "panel",
        group_by: GroupBy = "table",
        colors: Optional[Dict[str, str]] = None,
        n_cols: int = 3,
        xscale: str = "linear",
        yscale: str = "linear",
        *,
        resolver: GroupResolver | None = None,
        color_by: str | None = None,
        shape_by: str | None = None,
        panel_by: str | None = None,
        figure_by: str | None = None,
        shapes: dict[str, str] | None = None,
        x_label: str | None = None,
        y_label: str | None = None,
        max_figures: int = MAX_FIGURES,
        max_query_points: int = MAX_QUERY_POINTS,
        result_preview_rows: int = RESULT_PREVIEW_ROWS,
        result_preview_columns: int = RESULT_PREVIEW_COLUMNS,
        result_cell_chars: int = 48,
    ):
        if backend not in ("seaborn", "matplotlib"):
            raise ValueError("Unknown plotting backend. Choose seaborn (or matplotlib).")
        self.backend = "seaborn" if backend == "matplotlib" else backend
        self.figure_mode = figure_mode
        self.group_by = group_by
        self.colors = colors or {}
        self.n_cols = n_cols
        self.xscale = xscale
        self.yscale = yscale
        self.resolver = resolver
        self.color_by = color_by
        self.shape_by = shape_by
        self.panel_by = panel_by
        self.figure_by = figure_by
        self.shapes = shapes or {}
        self.x_label = x_label
        self.y_label = y_label
        self.max_figures = max_figures
        self.max_query_points = max_query_points
        self.result_preview_rows = result_preview_rows
        self.result_preview_columns = result_preview_columns
        self.result_cell_chars = result_cell_chars

    def _opt_in(self):
        return any(
            setting is not None
            for setting in (
                self.resolver,
                self.color_by,
                self.shape_by,
                self.panel_by,
                self.figure_by,
                self.x_label,
                self.y_label,
            )
        )

    # ── Public API ──────────────────────────────────────────────────────────

    @_themed
    def plot_raw(
        self, source: PrismDoc | TableModel | pd.DataFrame | Mapping[str, PrismDoc]
    ):
        """Scatter plot of raw data."""
        if self._opt_in() or isinstance(source, Mapping):
            frame = self.raw_data(source)
            if self.group_by == "prism_source":
                keys, title = ["source_file"], "source_file"
            else:
                keys, title = [
                    "source_file",
                    "origin",
                    "table_id",
                    "table_source",
                ], "table_source"
            return _views.xy_figures(
                self,
                frame,
                default_keys=keys if title in frame else (),
                title_column=title,
            )
        groups = self._raw_groups(source)
        b = self._backend()
        # Colours come from every dataset of the source, so a dataset keeps its colour in each panel.
        names = [
            name for frame in groups.values() if hue_col(frame) for name in frame[hue_col(frame)].unique()
        ]
        colors = {**style_map(names, {}, COLORS, universe=names), **self.colors}
        return b.figure(
            groups, b.draw_raw, self.figure_mode, self.n_cols, colors, xscale=self.xscale, yscale=self.yscale
        )

    @_themed
    def plot_fitted(
        self,
        source: Union[PrismDoc, TableModel],
        analysis: Optional[Union[str, AnalysisModel]] = None,
        *,
        saved: bool = False,
        show_raw: bool = True,
        xlim: tuple[float, float] | None = None,
        ylim: tuple[float, float] | None = None,
        ecx=None,
        x_padding_pct: float = 10,
        fit_filter: FitFilter | None = None,
        excluded_fits: Mapping[tuple, str] | None = None,
        raw_x_transform: Literal["linear", "log10"] | None = None,
    ):
        """Raw scatter with validated saved-equation curves overlaid.

        ``saved`` is kept for compatibility; every call uses the reviewed pipeline.
        """
        if isinstance(source, TableModel) and isinstance(analysis, AnalysisModel):
            source = PrismDoc(
                DocumentMeta.model_construct(),
                tables={source.sheet_id: source},
                analyses={analysis.analysis_id: analysis},
            )
            analysis = None
        data = self.prepare_fitted(
            source,
            analysis,
            xlim=xlim,
            ecx=ecx,
            x_padding_pct=x_padding_pct,
            fit_filter=fit_filter,
            excluded_fits=excluded_fits,
            raw_x_transform=raw_x_transform,
        )
        return self.plot_prepared_fitted(data, show_raw=show_raw, xlim=xlim, ylim=ylim)

    @_themed
    def plot_analysis_summary(
        self,
        source: Union[PrismDoc, AnalysisModel],
        params: Optional[List[str]] = None,
        error_bars: bool = True,
        analysis: Optional[str] = None,
        *,
        kind: Literal["bar", "jitter", "table"] | None = None,
        category_by: str | None = None,
        uncertainty: Literal["se", "ci", "none"] = "se",
        fit_filter: FitFilter | None = None,
        excluded_fits: Mapping[tuple, str] | None = None,
    ):
        """Bar chart with one subplot per fitted parameter. X-axis = datasets.

        Args:
            params: Parameter names to plot. Defaults to all available.
            error_bars: Whether to show SE error bars.
            analysis: Filter to a specific analysis by name (PrismDoc only).
        """
        if (
            kind is not None
            or self._opt_in()
            or isinstance(source, Mapping)
            or category_by
            or fit_filter is not None
            or excluded_fits is not None
            or uncertainty != "se"
        ):
            kind = kind or "bar"
            if kind not in ("bar", "jitter", "table") or uncertainty not in (
                "se",
                "ci",
                "none",
            ):
                raise ValueError(
                    "Choose bar, jitter or table with SE, CI or no error bars."
                )
            frame = self.analysis_summary_df(
                source,
                analysis,
                params=params,
                fit_filter=fit_filter,
                excluded_fits=excluded_fits,
            )
            if kind == "table":
                return frame
            complete = frame  # every saved series, so excluding one never recolours the others
            frame = frame.loc[frame.fit_reason.isna()] if not frame.empty else frame
            if frame.empty:
                return None
            panels = _views.parameter_panels(
                frame,
                params,
                category_by or self.color_by or "dataset",
                kind,
                uncertainty if error_bars else "none",
                self.colors,
                separate_datasets=category_by is None and self.color_by is None,
                universe=complete,
            )
            backend = self._backend()
            figures = backend.figure(
                panels,
                backend.draw_review_parameters,
                "panel",
                self.n_cols,
                {},
                yscale=self.yscale,
                label_width=max((len(p[1]) * theme.tick_slot(p[1]) for p in panels.values()), default=0.0),
                scale=self.yscale,
            )
            require_figure_limit(len(figures) if isinstance(figures, list) else 1, self.max_figures)
            return figures
        dfs = self._analysis_summary_dfs(source, analysis)
        b = self._backend()
        figs = [
            b.draw_summary_params(name, df, params, self.colors, error_bars, self.n_cols, self.yscale)
            for name, df in dfs.items()
        ]
        if not figs:
            return None
        return figs[0] if len(figs) == 1 else figs

    def raw_data(self, source) -> pd.DataFrame:
        """Return XY observations and bounded unavailable-table details in attrs."""
        rows = _review.raw_rows(source)
        resolved = _review.resolve_rows(rows, self.resolver)
        resolved.attrs.update(rows.attrs)
        return resolved

    def prepare_fitted(
        self,
        source,
        analysis: str | None = None,
        *,
        xlim=None,
        ecx=None,
        x_padding_pct=10,
        fit_filter: FitFilter | None = None,
        excluded_fits: Mapping[tuple, str] | None = None,
        require_observed_range: bool = False,
        raw_x_transform: Literal["linear", "log10"] | None = None,
        preserve_source_observations: bool = False,
    ) -> _review.FittedPlotData:
        """Prepare native-concentration curves and an audit of skipped fits.

        Exclusion keys are (source filename, table ID, analysis ID, dataset ID, fit UID).
        Prefix a key with the origin tuple when the same source occurs more than once.
        Require observed range for aggregation to avoid extrapolating from unverified data.
        The optional raw transform confirms X semantics for linked data from unsupported fits.
        Request source observations to retain the original X and Y and reasons for unusable cells.
        """
        return _review.prepare_fitted(
            source,
            analysis,
            xlim=xlim,
            ecx=ecx,
            x_padding_pct=x_padding_pct,
            resolver=self.resolver,
            fit_filter=fit_filter,
            excluded_fits=excluded_fits,
            require_observed_range=require_observed_range,
            raw_x_transform=raw_x_transform,
            preserve_source_observations=preserve_source_observations,
            max_query_points=self.max_query_points,
        )

    @_themed
    def plot_prepared_fitted(
        self, data: _review.FittedPlotData, *, show_raw=True, xlim=None, ylim=None
    ):
        """Render a prepared set of saved curves without recalculating the fits."""
        _review.validate_bounds(xlim, "X", self.xscale)
        _review.validate_bounds(ylim, "Y", self.yscale)
        return _views.xy_figures(
            self,
            data.raw.loc[data.raw.x_transform.ne("unknown")],
            curves=data.curves,
            guides=data.guides,
            default_keys=["source_file", "origin", "analysis_id", "analysis_source"],
            title_column="analysis",
            xlim=xlim,
            ylim=ylim,
            show_raw=show_raw,
            fitted=True,
        )

    def analysis_summary_df(
        self,
        source,
        analysis: str | None = None,
        *,
        params=None,
        fit_filter: FitFilter | None = None,
        excluded_fits: Mapping[tuple, str] | None = None,
    ) -> pd.DataFrame:
        """Return numeric estimate, SE and CI columns with row-level fit provenance."""
        rows = []
        for identity, _, fit, decision, reason in _review.reviewed_series(
            source,
            analysis,
            excluded_fits,
            fit_filter,
        ):
            row = {
                **identity,
                "fit_status": fit.status,
                "equation": fit.model_name or fit.equation,
                "r2": fit.goodness_of_fit.r2 if fit.goodness_of_fit else None,
                **decision,
                "fit_reason": reason,
            }
            for name, parameter in fit.parameters.items():
                if params is not None and name not in params:
                    continue
                for group, values in (
                    (f"estimate.{name}", parameter.estimates),
                    (f"se.{name}", parameter.se),
                    (f"ci.{name}_lower", parameter.ci_lower),
                    (f"ci.{name}_upper", parameter.ci_upper),
                ):
                    row[group] = values[0] if values else None
                row[f"ci.{name}_level"] = parameter.ci_level
                row[f"estimate_slots.{name}"] = len(parameter.estimates)
            rows.append(row)
        frame = pd.DataFrame(rows)
        if rows:
            frame["fit_reason"] = pd.Series(
                [row["fit_reason"] for row in rows], dtype=object
            )
        for column in frame:
            if column.startswith(("estimate.", "se.", "ci.")):
                frame[column] = pd.to_numeric(frame[column], errors="coerce")
        return _review.resolve_rows(frame, self.resolver)

    def analysis_result_sheets(
        self, source, analysis: str | None = None, *, result_sheet: str | None = None
    ) -> list[SavedResultSheet]:
        """Return extracted result sheets with original numeric values and indexes."""
        if isinstance(source, AnalysisModel):
            name = source.metadata.get("title", source.analysis_id)
            selected = [(None, name, source, "")] if analysis in (None, name, source.analysis_id) else []
        else:
            selected = _review.analyses(source, analysis)
        sheets = [
            SavedResultSheet(
                filename,
                model.analysis_id,
                model.metadata.get("title", key),
                table.sheet_id,
                table.metadata.get("result_view_name") or sheet,
                table.data.copy(),
                key,
                (document._analysis_origins or {}).get(key, ()) if document is not None else (),
                table.metadata.get("result_view_id"),
            )
            for document, key, model, filename in selected
            for sheet, table in model.result_tables.items()
        ]
        if not result_sheet:
            return sheets
        exact = [sheet for sheet in sheets if result_sheet in (sheet.sheet_id, sheet.result_view_id)]
        return exact or [sheet for sheet in sheets if result_sheet.casefold() == sheet.name.casefold()]

    def plot_analysis_tables(
        self, source, analysis: str | None = None, *, result_sheet: str | None = None
    ):
        """Render bounded table previews from extracted result sheets."""
        sheets = self.analysis_result_sheets(source, analysis, result_sheet=result_sheet)
        return self.render_result_tables(sheets)

    def render_result_tables(self, sheets: list[SavedResultSheet]):
        """Render one figure per previously selected, nonempty result sheet."""
        sheets = [sheet for sheet in sheets if not sheet.data.empty]
        require_figure_limit(len(sheets), self.max_figures)
        if not sheets:
            return []
        backend = self._backend()
        figures = []
        for sheet in sheets:
            frame = sheet.data.iloc[
                : self.result_preview_rows, : self.result_preview_columns
            ]
            if isinstance(frame.index, pd.MultiIndex):
                index = frame.index.to_frame(index=False, allow_duplicates=True)
            else:
                index = frame.index.to_frame(index=False)
            columns = [*index.columns, *frame.columns]
            headings = [
                (" | ".join(str(part) for part in name if str(part)) if isinstance(name, tuple) else str(name))[: self.result_cell_chars]
                for name in columns
            ]
            rows = [
                [str(value)[: self.result_cell_chars] for value in (*labels, *values)]
                for labels, values in zip(
                    index.itertuples(index=False, name=None),
                    frame.astype(object).where(frame.notna(), "").itertuples(index=False, name=None),
                )
            ]
            title = f"{sheet.analysis}: {sheet.name}"
            if sheet.source_file:
                title = f"{sheet.source_file} / {title}"
            figures.append(backend.draw_analysis_table(title[:120], headings, rows))
        return figures[0] if len(figures) == 1 else figures

    @_themed
    def plot_aggregated(
        self,
        report: AggregationReport,
        *,
        fit_display: Literal["mean", "range"] = "mean",
        show_raw=True,
    ):
        """Render mean predictions and optionally the variation across member curves."""
        if fit_display not in ("mean", "range"):
            raise ValueError("Fit display must be 'mean' or 'range'.")
        rows = report.summary
        if rows.empty:
            return None
        options = {
            "x_label": self.x_label or f"Concentration ({rows.x_unit.iloc[0]})",
            "y_label": self.y_label or f"Response ({rows.y_unit.iloc[0]})",
            "xscale": self.xscale,
            "yscale": self.yscale,
        }
        colors = style_map(rows["aggregation_group"], self.colors, COLORS, universe=rows["aggregation_group"])
        backend = self._backend()
        return backend.figure(
            {"Member aggregation": (rows, show_raw, fit_display == "range", options)},
            backend.draw_review_aggregate,
            "single",
            self.n_cols,
            colors,
            xscale=self.xscale,
            yscale=self.yscale,
        )

    # ── Data preparation ─────────────────────────────────────────────────

    def _raw_groups(self, source) -> Dict[str, pd.DataFrame]:
        if isinstance(source, pd.DataFrame):
            return {"data": source}
        if isinstance(source, TableModel):
            return {source.sheet_id: source.to_long_format()}
        if not isinstance(source, PrismDoc):
            return {}
        if self.group_by == "prism_source":
            buckets: Dict[str, list] = {}
            for tbl in source.tables.values():
                k = tbl.prism_source or source.prism_source or "unknown"
                buckets.setdefault(k, []).append(tbl.to_long_format())
            return {k: pd.concat(dfs, ignore_index=True) for k, dfs in buckets.items()}
        return {name: tbl.to_long_format() for name, tbl in source.tables.items()}

    def _analysis_summary_dfs(self, source, analysis_filter) -> Dict[str, pd.DataFrame]:
        """Return {analysis_name: full summary_df} for all matching analyses."""
        if isinstance(source, AnalysisModel):
            df = source.summary_df()
            return {source.metadata.get("title", source.analysis_id): df} if not df.empty else {}
        if not isinstance(source, PrismDoc):
            return {}
        out = {}
        for name, amodel in self._select_analyses(source, analysis_filter).items():
            df = amodel.summary_df()
            if not df.empty:
                out[name] = df
        return out

    def _summary_groups(self, source, param: str, analysis) -> Dict[str, pd.DataFrame]:
        if isinstance(source, AnalysisModel):
            df = self._param_df(source, param)
            return {source.metadata.get("title", source.analysis_id): df} if not df.empty else {}
        if not isinstance(source, PrismDoc):
            return {}
        out = {}
        for name, amodel in self._select_analyses(source, analysis).items():
            df = self._param_df(amodel, param)
            if not df.empty:
                out[name] = df
        return out

    # ── Helpers ──────────────────────────────────────────────────────────

    def _backend(self):
        from . import _sns as b

        return b

    def _select_analyses(self, doc: PrismDoc, name) -> Dict[str, AnalysisModel]:
        if isinstance(name, str):
            a = doc.analyses.get(name)
            return {name: a} if a else {}
        return doc.analyses

    def _param_df(self, analysis: AnalysisModel, param: str) -> pd.DataFrame:
        df = analysis.summary_df()
        if df.empty or ("estimate", param) not in df.columns:
            return pd.DataFrame()
        cols = {("info", "dataset"): "dataset", ("estimate", param): "estimate"}
        se_key = ("se", param)
        if se_key in df.columns:
            cols[se_key] = "se"
        result = df[list(cols.keys())].copy()
        result.columns = [cols[c] for c in result.columns]
        return result
