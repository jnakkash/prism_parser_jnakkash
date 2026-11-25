---
name: prism-plotting
description: Plot a Prism data table (raw measurements plus saved fits, or fit-parameter charts) in CompanyX colors and deliver validated images.
---

# Prism plotting

Tool results arrive as JSON with `evidence` (operation, `status`, counts, `figures`, `queued`, warnings, errors) and `text`. Describe the figure from `evidence`, never from a file name in the text.

## Run the tool in this turn

- A request to make a plot ("plot", "show me", "overlay", "colored by", "only CD4", "regenerate") calls the tool now. Never answer with "I will", "if you want, I can…" or a list of options. A question about a plot ("what does this mean?") is an explanation: answer it, make nothing.
- Missing prerequisite ("No data table yet"): call `build_data_table` with the files in the turn's files note (the user's current selection), apply any metadata the user gave with `edit_data_table` first, then plot. Ask only for what the tools cannot resolve.
- Make a first figure with the defaults below, state them in one line, then let the user adjust. Never ask which grouping or outlier rule to use first.

## Which request runs which tool

| The user wants | Call |
|---|---|
| raw measurements, "readout against titration", "overlay the saved fitted curves" | `plot_data_table` (`overlay_fits` true) |
| a chart of IC50, EC50, HillSlope, Top… by molecule, donor, file (jitter or bar) | `plot_fit_parameters` |
| a chart of IC10, IC20, IC90 (any ICx/ECx level) or of any other column of the fit, ICx/ECx or data table; "a jitter in seaborn", "plot that column", a custom pandas-style chart | `plot_table` (`source` fits, ecx or data; `kind` jitter, strip, box, bar or scatter; `filters={"level": "IC10"}` picks one level) |
| "extend the fit curves past the data", "wider curves" | `plot_data_table` with `x_padding_pct=100` (default 10, at most 300); the extension is dotted |
| the fitted-parameter table or molecule matrix | `build_fit_table` (data-table skill; a CSV) |
| a table as an image or figure, only when the user explicitly asks for one ("fancy table figure", "table as a picture", 2 or 3 significant figures) | `render_table_image` (also attaches the CSV; it refuses unless the user asked) |
| Vignette ("show me a vignette", the method gallery) | one file via `filters`; `plot_data_table`, `plot_fit_parameters` jitter, `plot_fit_parameters` bar, `build_fit_table` long and matrix, same `filters`; one line each; the pooled-mean view needs confirmed members, name it as not shown |
| pooled means, formal group or exclusion review | `review_prism_fits` (the only path with confirmation) |

Coloring, paneling, filtering, "define groups for plotting" and hiding poorly constrained fits (`max_relative_se`) never need review or confirmation. Aggregation and formal exclusions keep the review path. Do not call `review_prism_fits` or `render_prism_review` to make a chart.

## Defaults and styles

- `plot_data_table`: color by `derived_molecule`, one panel per file and table title, log concentration axis, CompanyX palette, saved fits overlaid. `filters` picks readouts, donors, cell types, files or molecules.
- Each category keeps one color, marker and line style per `color_by` field across raw points, fits, panels, filters, later renders and restarts; a new category never changes the others. When there are more categories than brand colors, markers and line styles separate them. "Use our CompanyX colors" needs no change: it is the only palette.
- Raw points are individual observations, saved fit curves are Prism's saved model predictions, fit-parameter dots are saved fit parameters, and a pooled mean is an aggregate. Never mix them or refit. Panels keep files, readouts, cell types and conditions apart; never pool because a molecule label is shared.

## Fit-parameter charts

- Defaults: parameter IC50, jitter, X = molecule (categories), one panel per file, log Y, fits within 100% SE. `color_by` takes any table column. "Within N% error" is `max_relative_se=N`. "Exclude outliers" means `outliers="iqr"` on the same plot or table (IC50 and EC50 only): do not start a review and do not ask for confirmation; state the rule and list the dropped fits; Prism saves an SE for LogIC50, so the relative SE of IC50 is SE(LogIC50) × ln 10. Report the counts of hidden fits by reason.
- Inhibition fits save IC50 and activation fits save EC50. When fits are hidden as "no saved IC50 (these fits save EC50)", make the EC50 chart for those files in the same turn and say which files use which.
- A fit without the X annotation is named by its dataset label; one without the color annotation shows as "(missing)". Say so and offer `edit_data_table`. A bar chart draws a grey median bar with every fit as a dot.

## Overlay limits (describe them exactly)

- Saved fits overlay only when the fit links to its dataset by file, sheet and dataset id. Tables without a verified X transform are drawn on stored X, raw points only. Fits of a plain Transform X result link to the raw dataset through Prism's stored column order; any other analysis output stays unlinked, with the reason.
- Supported saved equations: log(inhibitor) / log(agonist) vs response, variable slope (log X) and [inhibitor] / [agonist] vs response (linear X). Any other equation draws raw points with a warning. Fits Prism did not complete, Top ≤ Bottom, zero slope or non-finite parameters are skipped individually and named.
- Each panel's Y axis follows the measured points; a saved curve leaving that range is cut off and counted. Say the fit is poorly constrained there. Points with X ≤ 0 on a log axis are left out and counted; offer `xscale="linear"`.

## Figure limits and delivery

- At most 2 panels per figure (stacked, so the text stays readable in Teams; a chart with more than 12 categories is split into separately titled panels) and 6 figures per turn. When panels or figures are omitted the warnings say how many; tell the user and offer `filters` to choose.
- A figure exists only when `evidence.status` is ok or partial and `evidence.figures` > 0. Status `failed` or `figures` 0 means no figure was produced: say so, give the reason from `errors`/`warnings`, and never write "here is the figure".
- Rendered, queued and delivered are different states. `queued` is what the bot will send; the bot reports any card that could not be sent. A submitted card is not proof that the user saw it; every queued figure is also on the download card as a PNG.
- Every figure is shown in the chat and downloadable as PNG; tables are CSV downloads unless the user explicitly asks for a table image. There is no code execution: `plot_table` is the way to chart any column, and when it cannot (an unknown column, a kind it lacks) say so and list the valid columns the tool returned.
