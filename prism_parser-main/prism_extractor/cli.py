"""
prism CLI — command-line interface for prism-parser.

Usage:
    prism <command> [options]

Commands:
    info            Print summary of a Prism file
    list-tables     List table keys in a Prism file
    list-analyses   List analysis keys in a Prism file
    export-tables   Export tables to CSV
    export-analyses Export analysis summary to CSV
    export-long     Export all tables in long format to a single CSV
    plot            Visualize data (raw / fitted / summary)
    merge           Merge multiple Prism files and optionally export
"""

import argparse
import sys
from pathlib import Path

from .errors import ExportError, PrismError, UnsupportedOperationError
from .export import default_labels, flatten_columns, write_csv, write_manifest
from .models import PrismDoc
from .parser import PrismParser

# ── Helpers ──────────────────────────────────────────────────────────────────


def _parse(file: str, strict: bool = False) -> PrismDoc:
    doc = PrismParser(file, strict=strict).parse()
    inferred = 0
    for r in doc.report:
        if r.code == "layout_inferred":
            inferred += 1
        elif r.level in ("error", "warning"):
            where = r.sheet_id or r.source_file
            print(f"prism: {r.level} [{r.code}]: {r.message} ({where})", file=sys.stderr)
    if inferred:
        print(
            "prism: warning [layout_inferred]: column-to-dataset assignment "
            f"is inferred for {inferred} sheet(s)",
            file=sys.stderr,
        )
    return doc


def _record(args, *paths) -> None:
    """Note written files for --manifest; callers may run a command without main()."""
    vars(args).setdefault("outputs", []).extend(paths)


def _ensure_dir(path: str) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


# ── Command handlers ─────────────────────────────────────────────────────────


def cmd_info(args):
    summary = PrismParser.summarize(_parse(args.file, args.strict))
    for k, v in summary.items():
        print(f"{k}: {v}")


def cmd_list_tables(args):
    doc = _parse(args.file, args.strict)
    for tid in doc.list_tables():
        print(tid)


def cmd_list_analyses(args):
    doc = _parse(args.file, args.strict)
    for aid in doc.list_analyses():
        print(aid)


def _export_table(table, out_dir, key, taken, *, long, overwrite):
    if long:
        dest = write_csv(table.to_long_format(), out_dir, key, taken, overwrite=overwrite)
    else:  # wide keeps the X / RowTitles index
        df = flatten_columns(table.data)
        dest = write_csv(df, out_dir, key, taken, index=True, overwrite=overwrite)
    print(f"  wrote {dest}")
    return dest


def cmd_export_tables(args):
    doc = _parse(args.file, args.strict)
    args.docs = [doc]
    out_dir = _ensure_dir(args.output)
    taken: set[str] = set()
    for key, table in doc.tables.items():
        _record(args, _export_table(
            table, out_dir, key, taken, long=args.format == "long", overwrite=args.overwrite
        ))


def cmd_export_analyses(args):
    doc = _parse(args.file, args.strict)
    args.docs = [doc]
    df = doc.summarize_all_analyses()
    out_dir = _ensure_dir(args.output)
    dest = out_dir / "analyses_summary.csv"
    df.to_csv(dest, index=False)
    _record(args, dest)
    print(f"  wrote {dest}")


def cmd_export_long(args):
    doc = _parse(args.file, args.strict)
    args.docs = [doc]
    df = doc.to_long_format()
    dest = Path(args.output)
    dest.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(dest, index=False)
    _record(args, dest)
    print(f"  wrote {dest}")


def cmd_plot(args):
    from .plotting import PrismPlotter, theme

    doc = _parse(args.file, args.strict)
    args.docs = [doc]
    plotter = PrismPlotter(
        backend=args.backend,
        n_cols=args.n_cols,
        xscale=args.xscale,
        yscale=args.yscale,
    )

    plot_type = args.type
    look = {"title": args.title, "subtitle": args.subtitle, "caption": args.caption}

    def make(profile):
        presentation = theme.Presentation.from_args({"profile": profile, **look})
        if plot_type == "raw":
            return plotter.plot_raw(doc, presentation=presentation)
        if plot_type == "fitted":
            return plotter.plot_fitted(doc, analysis=args.analysis, presentation=presentation)
        return plotter.plot_analysis_summary(doc, analysis=args.analysis, presentation=presentation)

    if plot_type not in ("raw", "fitted", "summary"):
        print(f"Unknown plot type: {plot_type}", file=sys.stderr)
        return 1
    try:
        fig = make(args.profile)
    except ImportError as exc:
        print(f"Missing optional dependency for backend '{args.backend}': {exc}", file=sys.stderr)
        return 1

    if fig is None:
        raise UnsupportedOperationError("No fitted curves or data to plot")

    if args.output:
        formats = args.formats
        if formats is None:  # a .svg or .pdf output name keeps meaning that format
            suffix = Path(args.output).suffix.lstrip(".").lower()
            formats = suffix if suffix in ("svg", "pdf") else "png"
        _record(args, *_save_figure(fig, args.output, args.backend, make=make, profile=args.profile,
                                    formats=tuple(f.strip() for f in formats.split(",") if f.strip())))
    else:
        _show_figure(fig, args.backend)
    return 0


def _save_figure(fig, path: str, backend: str, *, make, profile: str = "teams", formats=("png",)):
    """Write each figure through the shared export pipeline: Teams preview PNG, full PNG, SVG and PDF as asked."""
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    import matplotlib.pyplot as plt

    from .plotting.export import export_figure_set

    figs = fig if isinstance(fig, list) else [fig]
    saved = []
    # The default file is one publication-layout PNG (10x7 in at 300 dpi). The Teams profile adds a full PNG, SVG, PDF.
    if profile == "publication":
        profiles = ("publication",)
    else:
        profiles = ("teams", "publication") if {"svg", "pdf"} & set(formats) else ("teams",)
    for i in range(len(figs)):
        stem = dest.stem + (f"_{i}" if len(figs) > 1 else "")

        def build(prof, i=i):
            built = make(prof.name)
            return built[i] if isinstance(built, list) else built

        report = export_figure_set(build, stem, dest.parent, formats=formats, profiles=profiles)
        for file in report.files.values():
            saved.append(file)
            print(f"  saved {file}")
        for role, state in report.status.items():
            if state != "ok":
                print(f"  {role} export {state}", file=sys.stderr)
        for name, issues in report.layout_issues.items():
            if issues:
                print(f"  layout warning ({name}): {'; '.join(issues[:3])}", file=sys.stderr)
    plt.close("all")
    return saved


def _show_figure(fig, backend: str):
    import matplotlib.pyplot as plt

    plt.show()


def cmd_merge(args):
    docs = args.docs = [_parse(f, args.strict) for f in args.files]
    labels = args.labels if args.labels else default_labels(args.files)
    if len(labels) != len(docs):
        raise ValueError("--labels count must match number of files")

    merged = PrismDoc.concat(docs, labels=labels)

    if args.export_tables:
        out_dir = _ensure_dir(args.export_tables)
        taken: set[str] = set()
        for key, table in merged.tables.items():
            _record(args, _export_table(
                table, out_dir, key, taken, long=True, overwrite=args.overwrite
            ))

    if args.export_analyses:
        out_dir = _ensure_dir(args.export_analyses)
        df = merged.summarize_all_analyses()
        dest = out_dir / "analyses_summary.csv"
        df.to_csv(dest, index=False)
        _record(args, dest)
        print(f"  wrote {dest}")

    if args.export_long:
        dest = Path(args.export_long)
        dest.parent.mkdir(parents=True, exist_ok=True)
        merged.to_long_format().to_csv(dest, index=False)
        _record(args, dest)
        print(f"  wrote {dest}")

    if not any([args.export_tables, args.export_analyses, args.export_long]):
        print(f"Merged {len(docs)} files: {len(merged.tables)} tables, {len(merged.analyses)} analyses.")
        print("Use --export-long, --export-tables, or --export-analyses to save output.")


# ── Argument parser ───────────────────────────────────────────────────────────

# Paths and run state stay out of the manifest's options, so two output folders give the same manifest.
_NOT_OPTIONS = {"func", "command", "file", "files", "output", "manifest", "export_tables",
                "export_analyses", "export_long", "docs", "outputs"}


def _add_manifest(p):
    p.add_argument("--manifest", default=None, metavar="PATH",
                   help="Write a JSON run record (inputs, options, counts, warnings, outputs) to PATH")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prism",
        description="Extract, export, and visualize GraphPad Prism data.",
    )
    sub = parser.add_subparsers(dest="command", metavar="command")
    sub.required = True

    # info
    p = sub.add_parser("info", help="Print summary of a Prism file.")
    p.add_argument("file", help="Path to .prism file")
    p.add_argument("--strict", action="store_true", help="Fail when any input was skipped")
    p.set_defaults(func=cmd_info)

    # list-tables
    p = sub.add_parser("list-tables", help="List table keys in a Prism file.")
    p.add_argument("file", help="Path to .prism file")
    p.add_argument("--strict", action="store_true", help="Fail when any input was skipped")
    p.set_defaults(func=cmd_list_tables)

    # list-analyses
    p = sub.add_parser("list-analyses", help="List analysis keys in a Prism file.")
    p.add_argument("file", help="Path to .prism file")
    p.add_argument("--strict", action="store_true", help="Fail when any input was skipped")
    p.set_defaults(func=cmd_list_analyses)

    # export-tables
    p = sub.add_parser("export-tables", help="Export tables to CSV files.")
    p.add_argument("file", help="Path to .prism file")
    p.add_argument("--format", choices=["wide", "long"], default="wide", help="Output format (default: wide)")
    p.add_argument("--output", default=".", help="Output directory (default: current dir)")
    p.add_argument("--overwrite", action="store_true", help="Replace existing files")
    p.add_argument("--strict", action="store_true", help="Fail when any input was skipped")
    _add_manifest(p)
    p.set_defaults(func=cmd_export_tables)

    # export-analyses
    p = sub.add_parser("export-analyses", help="Export analysis summary to CSV.")
    p.add_argument("file", help="Path to .prism file")
    p.add_argument("--output", default=".", help="Output directory (default: current dir)")
    p.add_argument("--strict", action="store_true", help="Fail when any input was skipped")
    _add_manifest(p)
    p.set_defaults(func=cmd_export_analyses)

    # export-long
    p = sub.add_parser("export-long", help="Export all tables merged into one long-format CSV.")
    p.add_argument("file", help="Path to .prism file")
    p.add_argument("--output", default="long_format.csv", help="Output file path (default: long_format.csv)")
    p.add_argument("--strict", action="store_true", help="Fail when any input was skipped")
    _add_manifest(p)
    p.set_defaults(func=cmd_export_long)

    # plot
    p = sub.add_parser("plot", help="Visualize Prism data.")
    p.add_argument("file", help="Path to .prism file")
    p.add_argument("--type", choices=["raw", "fitted", "summary"], default="raw", help="Plot type (default: raw)")
    p.add_argument(
        "--backend", choices=["seaborn", "matplotlib"], default="seaborn", help="Plotting backend (default: seaborn)"
    )
    p.add_argument("--output", default=None, help="Save the figure here (PNG preview; other formats beside it)")
    p.add_argument("--title", default=None, help="Main title (default: generated from the plot)")
    p.add_argument("--subtitle", default=None, help="Context line under the title")
    p.add_argument("--caption", default=None, help="Caption under the plot")
    p.add_argument("--profile", choices=["teams", "publication"], default="publication",
                   help="Layout profile (default: publication, 10x7 in at 300 dpi)")
    p.add_argument("--formats", default=None,
                   help="Comma-separated export formats: png,svg,pdf (default: png, or the --output extension)")
    p.add_argument("--analysis", default=None, help="Filter to a specific analysis ID (fitted/summary only)")
    p.add_argument("--n-cols", type=int, default=3, help="Subplot columns in panel mode (default: 3)")
    p.add_argument("--xscale", choices=["linear", "log"], default="linear", help="X-axis scale (default: linear)")
    p.add_argument("--yscale", choices=["linear", "log"], default="linear", help="Y-axis scale (default: linear)")
    p.add_argument("--strict", action="store_true", help="Fail when any input was skipped")
    _add_manifest(p)
    p.set_defaults(func=cmd_plot)

    # merge
    p = sub.add_parser("merge", help="Merge multiple Prism files and export.")
    p.add_argument("files", nargs="+", help="Paths to .prism files to merge")
    p.add_argument("--labels", nargs="+", default=None, help="Labels for each file (must match file count)")
    p.add_argument(
        "--export-tables", default=None, metavar="DIR", help="Export merged tables as long-format CSVs to DIR"
    )
    p.add_argument("--export-analyses", default=None, metavar="DIR", help="Export merged analysis summary CSV to DIR")
    p.add_argument("--export-long", default=None, metavar="PATH", help="Export merged long-format CSV to PATH")
    p.add_argument("--overwrite", action="store_true", help="Replace existing files")
    p.add_argument("--strict", action="store_true", help="Fail when any input was skipped")
    _add_manifest(p)
    p.set_defaults(func=cmd_merge)

    return parser


def _fail(exc: Exception, code: str, path=None) -> None:
    suffix = f" ({path})" if path else ""
    print(f"prism: error [{code}]: {exc}{suffix}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)  # argparse errors exit 2
    try:
        code = args.func(args) or 0
        if code == 0 and getattr(args, "manifest", None):
            write_manifest(
                args.manifest, command=args.command, docs=args.docs,
                inputs=[Path(f) for f in getattr(args, "files", None) or [args.file]],
                options={k: v for k, v in vars(args).items() if k not in _NOT_OPTIONS},
                outputs=vars(args).get("outputs", []),
            )
        return code
    except PrismError as exc:
        _fail(exc, exc.code, exc.path)
        return exc.exit_code
    except FileNotFoundError as exc:
        _fail(exc, "file_not_found", exc.filename)
        return 2
    except OSError as exc:
        _fail(exc, ExportError.code, exc.filename)
        return ExportError.exit_code
    except ValueError as exc:  # after PrismError, its subclass
        _fail(exc, "invalid_argument")
        return 2
    except Exception as exc:  # no traceback for users
        _fail(f"{type(exc).__name__}: {exc}", "internal_error")
        return 1


if __name__ == "__main__":
    sys.exit(main())
