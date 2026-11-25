# 04 — Scientific integrity audit

Evidence classes: **PROVEN** = reproduced by probe against the current checkout (`scratchpad/probe.py`, synthetic archives). **READ** = seen in source, not executed. **RISK** = plausible, unverified.

## 3.1 Raw-data preservation

| # | Finding | Class | Evidence | PRD | Severity |
|---|---|---|---|---|---|
| R1 | Wide CSV export drops the X / row-title index. Probe output: `Sig\n5\n6\n` for a table with X = 1, 2 | PROVEN | cli.py:65 `index=False` | FR-033 | **Critical** (silent data loss) |
| R2 | Combined `RowTitles`+`XData` table: plain long format sets `x` = row title (`a`,`b`) and leaves X in a separate `XData` column. Downstream code that trusts `x` reads text as X | PROVEN | containers.py:73-75; probe | FR-007, AT-03 | **Critical** |
| R3 | Sheets with unsafe table UID or missing CSV vanish with no message. Probe: 2 declared sheets → 0 tables, 0 warnings, empty stdout | PROVEN | data.py:81,86,95,100 | FR-004 | **Critical** (silent omission) |
| R4 | `PrismDoc.concat` without labels keeps one table of two | PROVEN | containers.py:304 | FR-005, AT-04 | High |
| R5 | Blank Y cells dropped from long output by default (`keep_missing=False`) | PROVEN | containers.py:86 | FR-008 | Medium. Documented by parameter, not by contract |
| R6 | When Prism's replicate counts are absent or inconsistent, columns are assigned by integer division with the remainder spread over the first datasets. Wrong assignment shifts values between datasets | READ | data.py:236-285. Flag set (data.py:155), but not in exports | FR-008 | High. Downstream plotting already refuses inferred layouts (`_review.py:259`, `curves.py:285`) so the main exposure is CSV export and long format |
| R7 | `column_map = {title: uid}` collapses same-titled datasets on one sheet | READ | data.py:149; compensated by `column_uids` only when exact | FR-009 | Medium |
| R8 | Text or non-numeric cells are not detected. CSV read with `header=None` dtype inference | READ | data.py:106 | FR-011 | Medium |
| R9 | Export filename from title containing `/` crashes; two titles sanitizing to one name would overwrite | PROVEN (crash) | cli.py:64; probe exit 1 `OSError` | FR-034 | High |
| R10 | Duplicate table titles within a file are preserved (`Dose`, `Dose (s2)`) | PROVEN good | data.py:60-76 | FR-009 | — |
| R11 | Archive hardening in place (members, size, symlink, encrypted, duplicate case-fold, device names) | READ + 2 tests | base.py:14-53 | FR-002 | — |

## x.xx Saved-fit fidelity

| # | Finding | Class | Evidence | Severity |
|---|---|---|---|---|
| F1 | Guarded API is strong: exact symbolic name and definition must match one of four supported equations; non-finite, Top ≤ Bottom, zero slope, non-positive midpoint, multiple estimate slots, model comparison all rejected | READ + tests | curves.py:29-111 | — |
| F2 | Legacy plot path draws a curve for an unsupported model. Probe: `generate_predicted` returns a frame for model "Totally different model"; `predict_from_x` rejects it. Exposed by CLI `plot --type fitted` and `PrismPlotter().plot_fitted(doc)` | PROVEN | plotting/curves.py:10-31; plotter.py:181-187; cli.py:102 | **Critical** (fabricated curve; PRD §13 release blocker) |
| F3 | Legacy `draw_fitted` takes `log10` of raw X unconditionally (`_sns.py:85-86`), wrong when saved X is already log (Transform X case) | READ | _sns.py:79-98 | High |
| F4 | `_match_raw` falls back to substring-in-title, then "first table with overlapping dataset names" | READ | plotter.py:587-599 | High (misattributed raw data) |
| F5 | `_hill` accepts fit status `unknown` as completed | READ | curves.py:97 | Low. Prism may omit status; flag it |
| F6 | `NonlinearRegressionResults._transform` takes the first equation string and first goodness-of-fit value per fit; undefined SE/CI map to `None` | READ | results.py:83,117,98-104 | Low |
| F7 | `curve_lookup` rows carry no `derived` flag, method or uncertainty note; `unit_status` = "unknown" always | READ | curves.py:332-347 | Medium |
| F8 | `FitFilter` parameter name match is case-sensitive; Prism writes `LogIC50` and `logIC50` both | READ | quality.py:29 vs curves.py:64-67 | Low-Medium (filter reports "missing estimate" for a present parameter) |
| F9 | Equation scope is four 4PL forms. Other saved models are rejected, never refit | READ | curves.py:29-47 | — (by design) |

## 3.3 Grouping and aggregation

| # | Finding | Class |
|---|---|---|
| G1 | `GroupResolver` enforces unique definition keys, empty-key rejection, `many_to_one` merge and preserves row order | READ + test |
| G2 | Aggregation: replicate-first per-member mean at each observed X, then cross-member mean/SD/median; fit mean/SD/median/min/max; member counts kept; unverified X scale excluded with reason | READ + tests |
| G3 | Fit values at observed X are `np.interp` over a 200-point log-spaced sampled curve, not exact evaluation. Error is small for default grid but not zero | READ. Document |
| G4 | `raw_sd`, `fit_sd` use pandas default ddof=1. Group of one → NaN. Appropriate, but undocumented | READ |
| G5 | Range envelope is labeled "member fit range" | READ + test. No CI mislabel found |
| G6 | Blinded labels: no library type. Safety rests on joining by UID keys, which `GroupResolver` enforces | READ |

## 3.4 Visualization

| # | Finding | Class |
|---|---|---|
| V1 | Static Agg backend only; no Plotly anywhere (`test_plotly_backend_is_not_available`) | READ + test |
| V2 | Axis labels default to `"x"`/`"y"` or "Concentration"; no unit text unless caller passes labels | READ |
| V3 | 6-figure cap and 25-point query cap raise `ValueError` | READ |
| V4 | Result-table figure truncates cells at 48 chars and shows 12×8 | READ |
| V5 | ECx guides and log-axis validation present (`validate_bounds`) | READ + tests |
| V6 | PNG/SVG/PDF exports rely on matplotlib's suffix dispatch; untested | RISK |

## Items not verified

- Real-file values (14 local `.prism` files) were not diffed against Prism's displayed results. No oracle is available in this session.
- Large-file performance (PRD 100 MB target) was not measured.
- Windows-only behavior (`PYTHONPATH`, path length) beyond the probe was not examined.
