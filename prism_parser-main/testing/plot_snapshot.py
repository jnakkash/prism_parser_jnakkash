"""Scientific plot-data snapshot: the numbers a figure draws, with no colours, fonts, positions or labels.

``figure_data(fig)`` lists, per axes, the arrays on the canvas. ``CASES`` renders one figure set per figure
path of the bot and the library. The regression test compares both to JSON baselines so a visual change
can never move a plotted value.
"""

import sys
import tempfile
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import pandas as pd  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))  # the test modules import each other by bare name

from prism_extractor import PrismParser  # noqa: E402
from prism_extractor.plotting import PrismPlotter  # noqa: E402
from prism_extractor.plotting.export import _num, figure_data  # noqa: E402,F401  (moved; kept importable here)
from prism_extractor.plotting.aggregation import summarize_aggregated_fits  # noqa: E402
from skills.prism_data_table import data_table as dt  # noqa: E402
from skills.prism_plotting import plotting as pl  # noqa: E402
from test_prism_skills import _prism  # noqa: E402

BASELINES = Path(__file__).parent / "baselines" / "plot_data"
BISPECIFIC = ["CD45(10-mid)/IL2RB(13-lead)", "CD45(10-high)xCD3", "Isotype", "DUA1023"]
SE = [0.1, 0.2, None, 2.0]  # same fixture as test_fit_parameters.files


class _Capture:
    """Records every figure saved through Figure.savefig, as the bot and the CLI save theirs."""

    def __enter__(self):
        self.figures, self._original = [], Figure.savefig
        capture = self

        def savefig(fig, *args, **kwargs):
            if fig not in capture.figures:
                capture.figures.append(fig)
            return capture._original(fig, *args, **kwargs)

        Figure.savefig = savefig
        return self

    def __exit__(self, *exc):
        Figure.savefig = self._original


def _listed(figures):
    figures = figures if isinstance(figures, list) else [figures]
    return [f for f in figures if isinstance(f, Figure)]


def _inputs(root: Path):
    files = [
        _prism(root / "20261015 CPI Assay DTX101 with FB and ANB.prism",
               [("t1", "JC 3303 CD4 Ki67", BISPECIFIC, 2), ("t2", "JC 2518 CD8 Ki67", BISPECIFIC, 2)], se=SE),
        _prism(root / "20261030 CHO APC DTX101.prism", [("t9", "ET 2597 CD4 Ki67", BISPECIFIC, 2)], se=SE),
    ]
    documents = {p.name: PrismParser(str(p)).parse() for p in files}
    table = dt.build(documents)
    return files, documents, table


def _case(render):
    """Wrap ``render(root, files, documents, table, out)`` into a no-argument case returning figures."""
    def run():
        with tempfile.TemporaryDirectory() as tmp, _Capture() as capture:
            root = Path(tmp)
            files, documents, table = _inputs(root)
            out = root / "out"
            returned = render(root, files, documents, table, out)
            figures = capture.figures + _listed(returned or [])
            return list(dict.fromkeys(figures))
    return run


def _doc(files, documents):
    return documents[files[0].name]


def _plotter_case(method):
    return _case(lambda root, files, documents, table, out: method(PrismPlotter(), _doc(files, documents)))


def _data_table(**kwargs):
    return _case(lambda root, files, documents, table, out: pl.plot(
        table, documents, out, color_by="derived_molecule", panel_by=["filename", "table_title"],
        style_state={}, **kwargs))


def _parameters(chart):
    return _case(lambda root, files, documents, table, out: pl.plot_parameters(
        dt.fit_table(table, documents), out, parameter="IC50", chart=chart, x="derived_molecule",
        color_by="derived_donor_group", panel_by="filename", max_relative_se=None, yscale="log", style_state={}))


def _plot_table(source, **kwargs):
    def render(root, files, documents, table, out):
        if source == "fits":
            frame, _ = dt.select_fits(dt.fit_table(table, documents), "IC50", None, None)
            y, noun = "IC50", "fits"
        elif source == "ecx":
            full = dt.ecx_table(table, documents, [10, 50, 90], "IC")
            frame, _ = dt.select_ecx(full, None, None)
            frame, y, noun = frame[frame["x"].notna()], "x", "rows"
        else:
            frame, _ = dt.select_ecx(table[table["status"].eq("valid")], None)
            y, noun = "y", "observations"
        return pl.plot_columns(frame, out, y=y, noun=noun, style_state={}, **kwargs)
    return _case(render)


def _table_image(source):
    def render(root, files, documents, table, out):
        if source == "ecx":
            kept, _ = dt.select_ecx(dt.ecx_table(table, documents, [10, 50, 90], "IC"), None, None)
            text, title = dt.ecx_preview(kept, len(kept), 3), "IC levels of saved fits"
        else:
            kept, _ = dt.select_fits(dt.fit_table(table, documents), "IC50", None, None)
            text, title = dt.fit_preview(kept, "IC50", len(kept), 3), "IC50 of saved fits"
        return pl.table_image(text, out, title=title, max_rows=40)
    return _case(render)


def _aggregate(display):
    def render(root, files, documents, table, out):
        members = pd.DataFrame([("A", "G", "nM", "%"), ("B", "G", "nM", "%")],
                               columns=["member_id", "aggregation_group", "x_unit", "y_unit"])
        raw = pd.DataFrame([("A", 1, 1), ("A", 1, 3), ("B", 1, 8), ("B", 2, 6)], columns=["member_id", "x", "y"])
        curves = pd.DataFrame([("A", 1, 2), ("A", 1.5, 3), ("B", 1, 8), ("B", 2, 7)],
                              columns=["member_id", "x", "y"])
        return PrismPlotter().plot_aggregated(summarize_aggregated_fits(raw, curves, members), fit_display=display)
    return _case(render)


def _cli(kind):
    def render(root, files, documents, table, out):
        from prism_extractor.cli import main

        assert main(["plot", str(files[0]), "--type", kind, "--output", str(out / "cli.png")]) == 0
    return _case(render)


def _review_fitted(root, files, documents, table, out):
    plotter = PrismPlotter(xscale="log")
    return plotter.plot_prepared_fitted(plotter.prepare_fitted(documents, ecx=[50], excluded_fits={}), show_raw=True)


CASES = {
    "plot_raw": _plotter_case(lambda p, doc: p.plot_raw(doc)),
    "plot_fitted": _plotter_case(lambda p, doc: p.plot_fitted(doc)),
    "plot_summary": _plotter_case(lambda p, doc: p.plot_analysis_summary(doc)),
    "plot_data_table": _data_table(),
    "plot_data_table_padding50": _data_table(x_padding_pct=50),
    "plot_data_table_no_overlay": _data_table(overlay_fits=False),
    "plot_data_table_linear_x": _data_table(xscale="linear"),
    "plot_fit_parameters_jitter": _parameters("jitter"),
    "plot_fit_parameters_bar": _parameters("bar"),
    "plot_table_fits": _plot_table("fits", kind="jitter", x="derived_molecule", color_by="derived_donor_group",
                                   panel_by="filename"),
    "plot_table_ecx": _plot_table("ecx", kind="jitter", x="derived_molecule", color_by="derived_donor_group",
                                  panel_by="filename"),
    "plot_table_data": _plot_table("data", kind="scatter", x="x", color_by="derived_molecule", panel_by="filename",
                                   xscale="log", yscale="linear"),
    "render_table_image_fits": _table_image("fits"),
    "render_table_image_ecx": _table_image("ecx"),
    "review_raw": _case(lambda root, files, documents, table, out: PrismPlotter().plot_raw(documents)),
    "review_fitted": _case(_review_fitted),
    "review_parameters_bar": _case(lambda root, files, documents, table, out: PrismPlotter(
        yscale="log").plot_analysis_summary(documents, kind="bar")),
    "review_parameters_jitter": _case(lambda root, files, documents, table, out: PrismPlotter(
        yscale="log").plot_analysis_summary(documents, kind="jitter", category_by="dataset")),
    "review_aggregate_mean": _aggregate("mean"),
    "review_aggregate_range": _aggregate("range"),
    "cli_plot_raw": _cli("raw"),
    "cli_plot_fitted": _cli("fitted"),
    "cli_plot_summary": _cli("summary"),
}


def snapshot(name: str) -> dict:
    """The figure data of one case, closing every figure it opened."""
    import matplotlib.pyplot as plt

    # pandas FutureWarning raised inside the production errorbar code (_sns.py) is not a plotted-value change
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=FutureWarning, message="Downcasting object dtype")
        figures = CASES[name]()
    try:
        return {"figures": [figure_data(f) for f in figures]}
    finally:
        plt.close("all")
