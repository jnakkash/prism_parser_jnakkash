"""Typed Teams workflow settings and preparation of review reports."""

from dataclasses import dataclass, field
from typing import Annotated, Literal

import pandas as pd
from pydantic import Field

from bot_analysis_workflow import (
    DATASET_KEYS,
    GroupField,
    WorkflowDraft,
    WorkflowError,
    WorkflowSettings,
    approved_definitions,
    approved_exclusions,
)
from prism_extractor.plotting import PrismPlotter
from prism_extractor.plotting._style import MAX_QUERY_POINTS
from prism_extractor.plotting.aggregation import summarize_aggregated_fits
from prism_extractor.plotting.plotter import Backend
from prism_extractor.plotting.grouping import GroupResolver
from prism_extractor.tables import summary_by_molecule


CurveAxis = Literal["x", "y", "ecx"]
OutputKind = Literal["raw", "fitted", "parameters", "saved_results", "molecules", "aggregate"]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]
QueryPoints = Annotated[list[Number], Field(min_length=1, max_length=MAX_QUERY_POINTS)]
Scale = Literal["linear", "log"]
Bounds = tuple[Number, Number]
MAX_AGGREGATE_AUDIT_ROWS = 50_000


class PlotSettings(WorkflowSettings):
    backend: Backend = "seaborn"
    yscale: Scale = "linear"


class XYSettings(PlotSettings):
    xscale: Scale = "linear"
    color_by: GroupField | None = None
    shape_by: GroupField | None = None
    panel_by: GroupField | None = None
    figure_by: GroupField | None = None


class RawSettings(XYSettings):
    pass


class FittedSettings(XYSettings):
    analysis: str | None = None
    show_raw: bool = True
    xlim: Bounds | None = None
    ylim: Bounds | None = None
    ecx: QueryPoints | None = None
    x_padding_pct: Annotated[float, Field(ge=0, le=100, allow_inf_nan=False, strict=True)] = 10


class ParameterSettings(PlotSettings):
    analysis: str | None = None
    params: Annotated[list[str], Field(min_length=1, max_length=20)] | None = None
    chart: Literal["table", "bar", "jitter"] = Field(
        default="table", description="table = numeric CSV only, no image; bar or jitter = PNG chart plus the CSV.")
    uncertainty: Literal["se", "ci", "none"] = "se"
    category_by: GroupField | None = None


class ResultSettings(WorkflowSettings):
    analysis: str | None = None
    result_sheet: str | None = Field(default=None, description="Exact saved result sheet ID or title.")
    backend: Backend = "seaborn"


class MoleculeSettings(WorkflowSettings):
    analysis: str | None = None
    params: Annotated[list[str], Field(min_length=1, max_length=20)] | None = None
    molecule_axis: Literal["columns", "rows"] = "columns"


class AggregateSettings(PlotSettings):
    xscale: Scale = "linear"
    query_x: QueryPoints | None = None
    show_raw: bool = True
    fit_display: Literal["mean", "range"] = "mean"


OUTPUT_SETTINGS = {
    "raw": RawSettings,
    "fitted": FittedSettings,
    "parameters": ParameterSettings,
    "saved_results": ResultSettings,
    "molecules": MoleculeSettings,
    "aggregate": AggregateSettings,
}


@dataclass
class OutputTable:
    name: str
    data: pd.DataFrame
    keep_index: bool = False
    source_column: str | tuple = "source_file"


@dataclass
class ReviewOutput:
    message: str
    tables: list[OutputTable] = field(default_factory=list)
    figure: object | None = None


def plotter_for(draft: WorkflowDraft, settings: WorkflowSettings) -> PrismPlotter:
    if isinstance(settings, ParameterSettings) and settings.chart == "table":
        chart_fields = {"backend", "yscale", "uncertainty", "category_by"}
        # Only settings that change a chart count; explicitly passing a default is harmless.
        if any(getattr(settings, name) != type(settings).model_fields[name].default
               for name in settings.model_fields_set & chart_fields):
            raise WorkflowError("Choose a bar or jitter chart to use chart settings.")
    style = {
        name: value for name, value in settings.model_dump(exclude_none=True).items()
        if name in {"backend", "xscale", "yscale", "color_by", "shape_by", "panel_by", "figure_by"}
    }
    grouped = any(name.endswith("_by") for name in style) or isinstance(settings, MoleculeSettings)
    grouped = grouped or bool(getattr(settings, "category_by", None))
    resolver = GroupResolver(approved_definitions(draft), DATASET_KEYS) if grouped else None
    if isinstance(settings, AggregateSettings) and ("groups" not in draft.confirmed or not draft.review.aggregation):
        raise WorkflowError("Aggregation requires confirmed membership, grouping, compatible X and Y units, and each member’s X transform.")
    return PrismPlotter(resolver=resolver, **style)


def prepare_output(documents, draft, settings, plotter, presentation=None) -> ReviewOutput:
    if isinstance(settings, RawSettings):
        raw = plotter.raw_data(documents)
        unavailable = raw.attrs.get("unavailable_table_count", 0)
        note = f" {unavailable} selected tables lack compatible XY data." if unavailable else ""
        if raw.empty:
            return ReviewOutput("No compatible raw XY observations." + note)
        return ReviewOutput("Raw observations in the saved table coordinates." + note,
                            [OutputTable("raw-observations", raw)], plotter.plot_raw(documents, presentation=presentation))
    if isinstance(settings, ResultSettings):
        return _saved_results(documents, plotter, settings)
    exclusions = approved_exclusions(draft)
    if isinstance(settings, FittedSettings):
        fitted = plotter.prepare_fitted(
            documents, settings.analysis, xlim=settings.xlim, ecx=settings.ecx,
            x_padding_pct=settings.x_padding_pct, excluded_fits=exclusions,
        )
        if fitted.audit.empty:
            return ReviewOutput("No saved fits matched this review output.")
        issues = fitted.audit["fit_reason"].notna() | fitted.audit["guide_warnings"].notna()
        note = f" {issues.sum()} fits have limitations recorded in the audit." if issues.any() else ""
        figure = plotter.plot_prepared_fitted(fitted, show_raw=settings.show_raw,
                                              xlim=settings.xlim, ylim=settings.ylim, presentation=presentation)
        return ReviewOutput("Saved fitted curves use native concentration coordinates." + note, [
            OutputTable("fit-audit", fitted.audit), OutputTable("linked-observations", fitted.raw),
            OutputTable("saved-predictions", fitted.curves), OutputTable("ecx-guides", fitted.guides),
        ], figure)
    if isinstance(settings, AggregateSettings):
        return _aggregate_output(documents, draft, plotter, settings, exclusions, presentation)
    summary = plotter.analysis_summary_df(documents, settings.analysis, params=settings.params,
                                          excluded_fits=exclusions)
    if summary.empty:
        return ReviewOutput("No saved parameter estimates matched this review output.")
    tables = [OutputTable("saved-parameters", summary)]
    if isinstance(settings, MoleculeSettings):
        included = summary.loc[summary["fit_reason"].isna()]
        if included.empty:
            return ReviewOutput("No included fitted estimates for the molecule matrix. See the numeric audit.", tables)
        if included["molecule"].isna().any():
            unmapped = included.loc[included["molecule"].isna(), "dataset"].astype(str)
            return ReviewOutput(
                f"The groups are confirmed, but {len(unmapped)} selected fits have no molecule "
                f"(for example {', '.join(unmapped.unique()[:5])}). Propose molecules for them in a new review "
                "and confirm it. See the numeric audit.", tables)
        matrix = summary_by_molecule(included, settings.params, molecule_column="molecule",
                                     molecule_axis=settings.molecule_axis, uncertainty="none")
        tables.append(OutputTable("molecule-estimates", matrix, keep_index=True))
        return ReviewOutput("Molecule estimate matrix and saved parameter uncertainty.", tables)
    figure = None
    if settings.chart != "table":
        figure = plotter.plot_analysis_summary(
            documents, settings.params, analysis=settings.analysis, kind=settings.chart,
            category_by=settings.category_by, uncertainty=settings.uncertainty, excluded_fits=exclusions,
            presentation=presentation,
        )
    return ReviewOutput("Saved parameter estimates and uncertainty.", tables, figure)


def _saved_results(documents, plotter, settings) -> ReviewOutput:
    sheets = plotter.analysis_result_sheets(documents, settings.analysis, result_sheet=settings.result_sheet)
    if not sheets:
        return ReviewOutput("No saved result sheets matched this review output.")
    if len(sheets) > 6:
        raise WorkflowError("Select an analysis or result sheet ID to download up to six saved result sheets.")
    tables = []
    for index, sheet in enumerate(sheets, start=1):
        frame = sheet.data.copy()
        source_column = "prism_source_file"
        provenance = {
            "prism_source_file": sheet.source_file, "prism_analysis_id": sheet.analysis_id,
            "prism_analysis": sheet.analysis, "prism_sheet_id": sheet.sheet_id,
            "prism_result_view": sheet.name, "prism_result_view_id": sheet.result_view_id,
        }
        for name, value in reversed(provenance.items()):
            key = (name, *("" for _ in range(frame.columns.nlevels - 1))) if isinstance(frame.columns, pd.MultiIndex) else name
            while key in frame.columns or key in frame.index.names:
                key = (key[0] + "_", *key[1:]) if isinstance(key, tuple) else key + "_"
            frame.insert(0, key, value)
            if name == "prism_source_file":
                source_column = key
        tables.append(OutputTable(f"saved-result-{index}", frame, keep_index=True, source_column=source_column))
    # Tables are CSV downloads only; no table image is rendered.
    return ReviewOutput(f"{len(sheets)} saved Prism result sheets with original indexes.", tables, None)


def _aggregate_output(documents, draft, plotter, settings, exclusions, presentation=None) -> ReviewOutput:
    keys = [*DATASET_KEYS, "fit_uid"]
    group_by_key = {group.key: group.fields.aggregation_group for group in draft.review.groups}
    members = pd.DataFrame([
        {**member.model_dump(), "member_id": f"member-{index}", "aggregation_group": group_by_key[member.key()]}
        for index, member in enumerate(draft.review.aggregation.members, start=1)
    ])
    raw, curves, audits = [], [], []
    for transform, selected in members.groupby("x_transform", sort=False):
        prepared = plotter.prepare_fitted(documents, excluded_fits=exclusions, require_observed_range=True,
                                          raw_x_transform=transform, preserve_source_observations=True)
        identity = selected[keys + ["member_id"]]
        selected_raw = prepared.source_raw.merge(identity, on=keys, validate="many_to_one")
        if selected_raw["x_transform"].ne(transform).any():
            raise WorkflowError("The confirmed X transform disagrees with a saved equation. Regenerate the review.")
        raw.append(selected_raw)
        curves.append(prepared.curves.merge(identity, on=keys, validate="many_to_one"))
        audits.append(prepared.audit[keys + ["fit_reason"]].merge(identity, on=keys, validate="one_to_one"))
    member_audit = members.merge(pd.concat(audits)[["member_id", "fit_reason"]], on="member_id", validate="one_to_one")
    if len(member_audit) != len(members):
        raise WorkflowError("A confirmed fit could not be resolved. Regenerate the review.")
    selected_raw = pd.concat(raw, ignore_index=True)
    usable = selected_raw.loc[selected_raw["raw_usable"].astype(bool)]
    report = summarize_aggregated_fits(usable, pd.concat(curves, ignore_index=True), member_audit,
                                       query_x=settings.query_x, max_audit_rows=MAX_AGGREGATE_AUDIT_ROWS)
    return ReviewOutput(
        "Confirmed member aggregation. Each physical dataset contributes once per concentration. The fitted range, when selected, is the member minimum and maximum.",
        [OutputTable("aggregate-summary", report.summary), OutputTable("aggregate-members", report.members),
         OutputTable("aggregate-observations", selected_raw)],
        plotter.plot_aggregated(report, fit_display=settings.fit_display, show_raw=settings.show_raw,
                                presentation=presentation),
    )
