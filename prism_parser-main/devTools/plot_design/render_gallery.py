"""Render the plot design gallery: every ``testing/plot_snapshot.CASES`` figure path plus five stress cases.

After the design change (default): each case is rendered in the Teams and the publication profile, checked with
``theme.validate_layout`` and written as ``<out>/<case>[_n]_<profile>.png``; a summary is printed and ``index.json``
written. Publication PNGs are rendered at full size, then downsized to ``--max-width`` pixels to keep the repository small.

Before the change (``--before --root <old checkout>/prism_parser-main``): the same cases are rendered with that checkout's
own code and its default look, as ``<out>/<case>[_n].png``. The old checkout needs ``testing/plot_snapshot.py``
(copy it from the commit that introduced it).

Run from ``prism_parser-main``:  ``python devTools/plot_design/render_gallery.py docs/plot_design/gallery/after``
"""

import argparse
import json
import sys
import warnings
from pathlib import Path


def _parse():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", help="output folder")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[2]), help="prism_parser-main to render")
    parser.add_argument("--before", action="store_true", help="render the old look: no theme profiles, no layout check")
    parser.add_argument("--max-width", type=int, default=1500, help="downsize publication PNGs wider than this (0 keeps them)")
    parser.add_argument("--only", nargs="*", help="render only these case names")
    return parser.parse_args()


ARGS = _parse() if __name__ == "__main__" else None
ROOT = Path(ARGS.root).resolve() if ARGS else Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "testing")]

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import plot_snapshot as ps  # noqa: E402
from prism_extractor import PrismParser  # noqa: E402
from prism_extractor.plotting import PrismPlotter  # noqa: E402
from skills.prism_data_table import data_table as dt  # noqa: E402
from skills.prism_plotting import plotting as pl  # noqa: E402
from test_prism_skills import _prism  # noqa: E402


def _many(root, labels, title="JC 2518 CD4 Ki67"):
    files = [_prism(root / "20260302 CPI Many.prism", [("t1", title, labels, 2)], se=[0.1] * len(labels))]
    documents = {p.name: PrismParser(str(p)).parse() for p in files}
    return documents, dt.build(documents)


def _stress_cases():
    def long_labels(root, files, documents, table, out):
        fits = dt.fit_table(table, documents)
        long = "IC$_{50}$ " + "very long descriptive molecule name " * 3
        fits = fits.assign(derived_molecule=fits["derived_molecule"].replace({"DUA1023": long}))
        return pl.plot_parameters(fits, out, parameter="IC50", chart="jitter", x="derived_molecule",
                                  color_by="derived_donor_group", panel_by="filename", max_relative_se=None,
                                  yscale="log", style_state={})

    def many_categories(root, files, documents, table, out):
        documents, table = _many(root, [f"molecule {i:02d} variant" for i in range(9)])
        return pl.plot_parameters(dt.fit_table(table, documents), out, parameter="IC50", chart="jitter",
                                  x="derived_molecule", panel_by=None, max_relative_se=None, yscale="log",
                                  style_state={})

    def many_series(root, files, documents, table, out):
        documents, table = _many(root, [f"molecule {i:02d}" for i in range(8)])
        return pl.plot(table, documents, out, color_by="derived_molecule", panel_by=["filename", "table_title"],
                       style_state={})

    def missing_values(root, files, documents, table, out):
        table = table.copy()
        table.loc[table.index[::7], "y"] = np.nan
        return pl.plot(table, documents, out, color_by="derived_molecule", panel_by=["filename", "table_title"],
                       overlay_fits=False, style_state={})

    def ecx_guides(root, files, documents, table, out):
        plotter = PrismPlotter(xscale="log")
        return plotter.plot_prepared_fitted(plotter.prepare_fitted(documents, ecx=[20, 50, 80], excluded_fits={}),
                                            show_raw=True)

    return {
        "stress_long_labels": ps._case(long_labels),
        "stress_many_categories": ps._case(many_categories),
        "stress_many_series": ps._case(many_series),
        "stress_missing_values": ps._case(missing_values),
        "stress_ecx_guides": ps._case(ecx_guides),
    }


def _shrink(path: Path, max_width: int):
    if not max_width:
        return
    with Image.open(path) as image:
        if image.width <= max_width:
            return
        small = image.convert("RGB").resize((max_width, round(image.height * max_width / image.width)), Image.LANCZOS)
    small.save(path, optimize=True)


def _run(case):
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=FutureWarning)
        return case()


def main(args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cases = {**ps.CASES, **_stress_cases()}
    names = [n for n in cases if not args.only or n in args.only]
    rows = []
    if args.before:
        for name in names:
            try:
                figures = _run(cases[name])
            except Exception as exc:  # an old checkout may lack a path; the gallery says so
                rows.append({"case": name, "profile": "before", "file": None, "issues": [f"not rendered: {exc!r}"]})
                continue
            for i, fig in enumerate(figures, 1):
                file = out / (f"{name}.png" if len(figures) == 1 else f"{name}_{i}.png")
                fig.savefig(file, dpi=128, facecolor="white")
                _shrink(file, args.max_width)
                rows.append({"case": name, "profile": "before", "file": file.name, "issues": []})
            plt.close("all")
    else:
        from prism_extractor.plotting import export, theme

        recorded = []
        real_export = export.export_figure_set

        def record(build, *a, **k):  # the pipeline paths hand their build to export_figure_set: keep it per profile
            recorded.append(build)
            return real_export(build, *a, **k)

        export.export_figure_set = pl.export_figure_set = record

        def finish(fig, profile, label, i, many, issues=None):
            file = out / (f"{label}_{i}_{profile.name}.png" if many else f"{label}_{profile.name}.png")
            FigureCanvasAgg(fig)  # a figure closed by the exporter has lost its canvas
            if issues is None:  # library figure: the exporter's one retry (larger canvas, never smaller text)
                issues = theme.validate_layout(fig)
                if issues:
                    width, height = fig.get_size_inches()
                    fig.set_size_inches(width * 1.2, height * 1.2)
                    issues = theme.validate_layout(fig)
            fig.savefig(file, dpi=export._fit_dpi(fig, profile, export.CARD_MAX_PX if profile.name == "teams" else None),
                        facecolor="white")
            with Image.open(file) as image:
                size = image.size
            _shrink(file, args.max_width if profile.name == "publication" else 0)
            rows.append({"case": name, "profile": profile.name, "file": file.name, "issues": issues,
                         "rendered_px": list(size)})

        for name in names:
            for profile in theme.PROFILES.values():
                recorded.clear()
                with theme.theme_context(profile):
                    library = _run(cases[name])
                    if recorded:  # bot and CLI paths: rebuild every figure in this profile, as the exporter does
                        builds = list(recorded)
                        built = [export._build(build, profile.name, 1.0) for build in builds]
                        for i, (fig, issues, _) in enumerate(built, 1):
                            finish(fig, profile, name, i, len(built) > 1, issues)
                    else:  # library plotters: the figure is built in the ambient profile
                        for i, fig in enumerate(library, 1):
                            finish(fig, profile, name, i, len(library) > 1)
                plt.close("all")
        export.export_figure_set = real_export
    for row in rows:
        row["bytes"] = (out / row["file"]).stat().st_size if row["file"] else 0
    (out / "index.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    bad = [r for r in rows if r["issues"]]
    for row in rows:
        print(f"{row['file'] or row['case']:60s} {row['profile']:12s} {row.get('rendered_px', '')} "
              f"{row['bytes'] // 1024} KB  {row['issues'] or 'ok'}")
    print(f"{len(rows)} images, {len(bad)} with layout issues")
    return 1 if bad and not args.before else 0


if __name__ == "__main__":
    sys.exit(main(ARGS))
