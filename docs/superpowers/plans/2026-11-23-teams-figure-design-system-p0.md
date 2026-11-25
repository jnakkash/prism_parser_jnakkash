# Teams Figure Design System and In-Place Figure Cards (P0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give every figure on `main` the CompanyX look, one card with Save PNG/SVG under the image, and in-place Customize, Reset and Refresh, without changing any scientific value.

**Architecture:** Port `main_2`'s `theme.py` and `export.py` and apply them to every renderer. Every figure goes through `export_figure_set`. Each figure gets a persisted record (`figure_store.py`, the PlotSpec): tool, args, presentation and revisions. Card actions (`Action.Execute` → `adaptiveCard/action` invoke) replay the recorded tool call with new presentation settings and replace the original card in place.

**Tech Stack:** Python 3.13, matplotlib/seaborn, aiohttp, `microsoft-agents-*` 0.8.0, Adaptive Cards 1.5, pytest.

**Spec:** `docs/superpowers/specs/2026-11-23-teams-figure-design-system-p0-design.md` (decisions D1–D4, §12 calls). Read it before any task.

**Working dir:** worktree branch `feat/teams-figure-design-system-p0`. Run tests from `prism_parser-main/` with `python -m pytest`. Reference code: `git show main_2:<path>` and `git show <commit> -- <path>`.

## Global Constraints

- Scientific values never change: raw points, fitted parameters, ECx/ICx, `extrapolated` flags, groupings, existing CSV outputs (spec §5).
- Port from `main_2` only design-system hunks; never port comparison tools, heatmap, ranking, recipes, normalization, bundle (D1). Any `main_2` hunk that touches a calculation is skipped and logged as a `Ruling:` line in the ledger.
- Tokens: brand `#51AEE2 #47A2D4 #F9B104 #FFA60D #00023D #FFFFFF #000000`; categorical order `#51AEE2, #F9B104, #00023D, #FFA60D, #47A2D4, #000000`; grid `#E6E6E6`; font DejaVu Sans; min 10 pt; Teams 8×5.5 in @**128** dpi = 1024×704 px (Teams card images ≤ 1024×1024, < 1 MB; spec §6.1); publication 10×7 in @300 dpi = 3000×2100 px; `svg.fonttype=path`, `pdf.fonttype=42`.
- Theme is scoped (`theme_context`); no global `rcParams` mutation outside it.
- Links: existing `bot_storage.asset_url`/`authorized_asset`, TTL `ASSET_TTL_SECONDS = 900` for preview **and** downloads (D2, D4).
- Adaptive Card `version: "1.5"`, `msteams.width: "Full"`; card `data` carries only `verb`, `figure_id`, `revision` and inputs; never identity.
- Owner = `bot_storage.turn_owner(activity)`; every card action checks it; fail closed.
- Invoke replies within 3 s; work that can take longer runs after the reply. A full export takes 3.7–18.5 s (spec §6.1), so Customize/Reset always finish in the background through `continue_conversation_with_claims`. Every card change is persisted with `update_activity` on the original message id (`reply_to_id`).
- No figure file is ever listed on the separate download card when its figure card was delivered.
- Feature flag `ENABLE_FIGURE_CARD_ACTIONS` (default `True`) in `config.DefaultConfig`.
- `MAX_FIGURES = 6` per turn unchanged.
- Never log tokens, signed URLs, `downloadUrl` or file contents.
- Agent routing per `CLAUDE.md`: each task names its implementer; scientific tasks get `scientific-validator` before task review.

## Review Focus

1. **A tool that draws several figures** (panels split across PNGs) → Customize on figure 2 replays and replaces only figure 2. Test in Task 6.
2. **Hostile or odd Customize text** (`$x$`, `<script>`, control characters, 500-char title, "IC₅₀") → rendered literally via `safe_text`, capped at 200 chars, no mathtext error. Test in Task 6.
3. **Bot restart between card send and click** → record loads from disk and the action works; a record left `updating` is reverted. Test in Task 7.
4. **Group chat, another member clicks** Customize/Reset/Refresh → "Only the person who created this figure can change it."; Save links still work while valid. Test in Task 7.
5. **Series labels with commas, quotes, `$`, emoji or 200 characters** → rows still map by index; legend text stays literal. Test in Task 7 (`test_series_rows_from_record`).
6. **Click after retention removed the record**, or after the source data table was edited → clear refusal, the card keeps its links. Test in Task 7.

---

### Task 1: Scientific plot-data baseline (before any visual change)

Implementer: `sonnet-engineer`. Validator: `scientific-validator`.

**Files:**
- Create: `prism_parser-main/testing/plot_snapshot.py`
- Create: `prism_parser-main/testing/test_plot_data_regression.py`
- Create: `prism_parser-main/testing/baselines/plot_data/*.json` (generated)

**Interfaces:**
- Produces: `figure_data(fig) -> dict` with, per axes (in order) and artist type, the drawn arrays: `Line2D` xy, `PathCollection` offsets, `Rectangle`/bar heights and x, `PolyCollection` (fill_between) vertices; floats rounded to 12 significant digits. No colours, fonts or positions.
- Produces: `CASES: dict[str, Callable[[], list[Figure]]]`, one case per figure path on `main`: `plot_raw`, `plot_fitted`, `plot_summary` (via `PrismPlotter` on `testing/fixtures.py` files), `plot_data_table` (incl. `x_padding_pct=50` and `overlay_fits=False`), `plot_fit_parameters` (jitter, bar), `plot_table` (fits, ECx with `ecx_levels=[10, 50, 90]`, data table), `render_table_image`, each `render_prism_review` figure kind, CLI plot.

- [ ] **Step 1:** Write `figure_data` and `CASES`; reuse fixture loaders already in `testing/fixtures.py` and `testing/test_plot_table.py`.
- [ ] **Step 2:** Generate baselines on the unchanged code: `python -m testing.test_plot_data_regression --write` writes one JSON per case.
- [ ] **Step 3:** Test `test_plot_data_unchanged[case]` asserts `figure_data(...) == json.load(baseline)` for every case.
- [ ] **Step 4:** Run `python -m pytest testing/test_plot_data_regression.py -v`. Expected: all PASS on unchanged code.
- [ ] **Step 5:** Commit `test: plot-data baselines for every figure path before the theme port`.

This test must stay green through every later task. A task that changes it fails review, unless a ledgered `Ruling:` says an array changed for presentation-only reasons (e.g., dense curve sampling for a wider canvas). Such a ruling must be confirmed by `scientific-validator`.

### Task 2: Theme and export modules

Implementer: `haiku-implementer` (verbatim port with tests).

**Files:**
- Create: `prism_parser-main/prism_extractor/plotting/theme.py` (= `git show main_2:prism_parser-main/prism_extractor/plotting/theme.py`)
- Create: `prism_parser-main/prism_extractor/plotting/export.py` (= `main_2` version)
- Modify: `prism_parser-main/prism_extractor/plotting/_style.py` (`COLORS` = `theme.CATEGORICAL`; keep `MARKERS`, `MAX_FIGURES`, `require_figure_limit`, `query_values`, `style_map`)
- Modify: `prism_parser-main/prism_extractor/plotting/__init__.py` (export `theme`, `export_figure_set`)
- Test: `prism_parser-main/testing/test_theme.py` (= `main_2` version, adjusted only for imports)
- Add to `theme.py`: `SeriesStyle(color: str, marker: str, filled: bool, linewidth: float | None)`; `SERIES_COLORS` (the six CompanyX colours, Okabe–Ito `#E69F00 #56B4E9 #009E73 #F0E442 #0072B2 #D55E00 #CC79A7`, `#000000`); `SERIES_MARKERS = {"circle": "o", "square": "s", "diamond": "D", "triangle up": "^", "triangle down": "v", "cross": "P", "x": "X", "star": "*"}`; `Presentation.series: dict[int, SeriesStyle] | None` validated in `from_args` (colour in `SERIES_COLORS` or `^#[0-9A-Fa-f]{6}$`, marker key in `SERIES_MARKERS`, linewidth 0.5–6); `apply_series_styles(fig, series: dict[int, SeriesStyle]) -> None` restyles every artist whose gid is `series:<i>` (Line2D colour/marker/markerfacecolor/linewidth, collections face/edge colour and marker path, patches face colour), called by `apply_text(..., series=None)` before the legend is collected; `extract_series(fig) -> list[dict]` returns `{index, label, color, marker, filled, linewidth, kinds}` per series gid.
- Add `THEME_VERSION = "dualitas-1"` to `theme.py`; change `TEAMS` to `Profile("teams", (8.0, 5.5), 128, ...)` (other fields as `main_2`).

**Interfaces:**
- Produces (exact `main_2` API): `theme.TEAMS`, `theme.PUBLICATION`, `theme.PROFILES`, `theme.CATEGORICAL`, `theme.GRID`, `theme.DUALITAS`, `theme.theme_context(profile, scale)`, `theme.Presentation.from_args(mapping)`, `theme.Presentation.text(default)`, `theme.FigureText`, `theme.default_text(kind, **context)`, `theme.apply_text(fig, text, profile=None, *, legend="right")`, `theme.validate_layout(fig) -> list[str]`, `theme.safe_text`, `theme.tick_text`, `theme.sequential_cmap`, `theme.diverging_cmap`, `export.export_figure_set(build, stem, folder, *, formats=("png","svg","pdf"), profiles=("teams","publication"), font_scale=1.0) -> ExportReport`, `export.valid_png/valid_svg/valid_pdf`.

- [ ] **Step 1:** Copy `test_theme.py`; run `python -m pytest testing/test_theme.py -v`. Expected: FAIL (`ModuleNotFoundError: prism_extractor.plotting.theme`).
- [ ] **Step 2:** Copy the two modules, update `_style.py` and `__init__.py`.
- [ ] **Step 3:** Add `test_theme_context_restores_rcparams` (rcParams equal before/after a `theme_context` block), `test_categorical_order` (asserts the exact sequence from Global Constraints) `test_teams_preview_within_card_limit` (an exported preview is ≤ 1024×1024 px and < 1 MB), `test_series_style_validation` (bad hex, unknown marker, linewidth 9 rejected), `test_apply_series_styles_restyles_all_tagged_artists_and_legend` and `test_series_styles_change_no_data`.
- [ ] **Step 4:** Run `python -m pytest testing/test_theme.py testing/test_plot_data_regression.py -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: CompanyX theme and shared export pipeline`.

### Task 3: Library renderers themed (`prism_extractor/plotting`, CLI)

Implementer: `sonnet-engineer`. Validator: `scientific-validator`.

**Files:**
- Modify: `prism_parser-main/prism_extractor/plotting/{plotter,_sns,_views,_review,curves,grouping}.py`, `prism_parser-main/prism_extractor/cli.py`
- Test: `prism_parser-main/testing/test_plot_theme_library.py` (from `main_2`, trimmed to tools on `main`)

**Interfaces:**
- Consumes: Task 2 API.
- Produces: every `PrismPlotter` method accepts keyword `presentation: theme.Presentation | None = None` and returns figures drawn inside `theme_context`, with `apply_text` titles from `default_text`, `xlabel`/`ylabel` overrides applied, and `presentation.series` passed to `apply_text`. Every artist of a legend series carries `gid="series:<i>"` (i = position in the sorted legend). Signatures are otherwise unchanged.
- Produces: `stable_categories(values: Iterable, universe: Iterable) -> dict[str, int]`, in `_style.py`. It maps each category to its index in `sorted(set(universe))`. Colour and marker = index into `CATEGORICAL`/`MARKERS` (cycling). The universe is the category column of the unfiltered source table.

- [ ] **Step 1:** Port tests from `git show main_2:prism_parser-main/testing/test_plot_theme_library.py` for raw, fitted, summary and CLI. Add `test_filter_keeps_colour`: filtering out one molecule leaves every remaining molecule's colour unchanged. Run them; expected FAIL.
- [ ] **Step 2:** Port the presentation hunks of `git show 7f52bf0 2f60750 816bba5 -- prism_parser-main/prism_extractor/plotting prism_parser-main/prism_extractor/cli.py` onto `main`'s versions. Keep `main`'s release-x.xx behaviour: `fffe321` (fitted plots use only validated saved equations) and the ICx extrapolation flag.
- [ ] **Step 3:** Run `python -m pytest testing/test_plot_theme_library.py testing/test_plot_data_regression.py testing/test_library_plots.py testing/test_fitted_path.py testing/test_cli.py -v`. Expected: PASS.
- [ ] **Step 4:** Commit `feat: themed library renderers and CLI`.

### Task 4: Skill renderers themed (`skills/prism_plotting/plotting.py`)

Implementer: `sonnet-engineer`. Validator: `scientific-validator`.

**Files:**
- Modify: `prism_parser-main/skills/prism_plotting/plotting.py`, `prism_parser-main/skills/prism_plotting/SKILL.md`
- Test: `prism_parser-main/testing/test_plot_theme_skills.py` (from `main_2`, trimmed)

**Interfaces:**
- Consumes: Task 2 API, `stable_categories` (Task 3).
- Produces: `plot(...)`, `plot_columns(...)`, `plot_parameters(...)` and `table_image(...)` each accept `presentation: theme.Presentation | None = None`. Each returns `RenderResult` with a new field `builds: list[Callable[[Profile], Figure]]`, one per PNG in `png_paths`, so the bot can export every profile. They no longer `savefig` at 150 dpi themselves; they write only the preview via `export_figure_set` and keep `png_paths` pointing at previews.
- Same contract as Task 3 for `presentation` (axis titles, `series` overrides, `series:<i>` gids on points, curves, bands and bars).
- `presentation.series` is never merged into `style_state`; `data_table.save_styles` receives only the automatic registry (D6).
- Dotted = extrapolated stays; `x_padding_pct` semantics unchanged; ECx guides unchanged.

- [ ] **Step 1:** Port tests; add `test_extrapolated_segment_still_dotted` (linestyle of the padded part is `":"`), `test_series_override_figure_only` (styles file on disk unchanged after a render with `series` overrides) and `test_series_gids_cover_points_and_curves`. Run them; expected FAIL.
- [ ] **Step 2:** Port the presentation hunks of `git show c4b4b85 2f60750 816bba5 -- prism_parser-main/skills/prism_plotting/plotting.py` onto `main` (skip comparison-module hunks).
- [ ] **Step 3:** Run `python -m pytest testing/test_plot_theme_skills.py testing/test_plot_data_regression.py testing/test_plot_table.py testing/test_table_image.py testing/test_prism_skills.py -v`. Expected: PASS.
- [ ] **Step 4:** Commit `feat: themed skill renderers with per-profile builds`.

### Task 5: Bot export pipeline and presentation parameters

Implementer: `sonnet-engineer`.

**Files:**
- Modify: `prism_parser-main/app.py` (`_save_plot`, `_queue_figures`, figure tools, `TOOL_FUNCTIONS` neighbourhood)
- Modify: `prism_parser-main/ai_agent.py` (`TOOLS` schemas for figure tools)
- Modify: `prism_parser-main/bot_storage.py` (`TurnFiles.figure_meta: dict`, `TurnFiles.card_linked: set[str]`)
- Test: `prism_parser-main/testing/test_figure_exports.py`

**Interfaces:**
- Produces: `PRESENTATION_KEYS = ("title","subtitle","caption","legend","font_scale","xlabel","ylabel","xlim","ylim","xscale","yscale")` and `CUSTOMIZE_FIELDS: dict[str, tuple[str, ...]]`:
  `PRESENTATION_KEYS` also holds `"series"`. `plot_raw`, `plot_fitted`: all keys. `plot_summary`, `plot_fit_parameters`, `plot_table`: all except `xscale`, `xlim` (they keep `xlabel`, D5). `plot_data_table`: all except `yscale`. `render_table_image`: `title`, `subtitle`, `font_scale`. `render_prism_review`: none.
- Produces: each figure tool in `CUSTOMIZE_FIELDS` with a non-empty tuple accepts those keys as optional keyword args, validated by `theme.Presentation.from_args`. They also appear in `ai_agent.TOOLS` schemas with short descriptions.
- Produces: `_save_plot(fig_or_builds, name) -> Path | list[Path]` and `_queue_figures(result, operation)` write, per figure: `<stem>.png`, `<stem>_full.png`, `<stem>.svg`, `<stem>.pdf`, `<stem>_data.csv` (from `testing/plot_snapshot.figure_data`, moved to `prism_extractor/plotting/export.py` as `plotted_data_frame(fig) -> pd.DataFrame`, CSV formula-injection safe via the existing CSV writer) and `<stem>_provenance.json`. They fill `turn.figure_meta[preview_name] = {"title", "subtitle", "caption", "links": {"full", "svg", "pdf", "data", "provenance"}}`.

- [ ] **Step 1:** Tests:
  - `test_every_figure_tool_writes_full_set`: for each tool, full PNG 3000×2100 ±2% (10×7 @300 dpi), preview ≤ 1024×1024 px and < 1 MB, and the svg/pdf/data/provenance files exist and are valid.
  - `test_presentation_only_changes_no_data`: the `_data.csv` with and without a title/legend/font change is byte-identical.
  - `test_bad_presentation_rejected`: `font_scale=3` gives a clear message and no files.
  Run them; expected FAIL.
- [ ] **Step 2:** Implement.
- [ ] **Step 3:** Run `python -m pytest testing/test_figure_exports.py testing/test_plot_data_regression.py testing/test_library_bot_integration.py testing/test_skill_alignment.py -v`. Expected: PASS.
- [ ] **Step 4:** Commit `feat: every bot figure exports preview, 300 dpi PNG, SVG, PDF, data and provenance`.

### Task 6: Figure record (PlotSpec) and call recording

Implementer: `sonnet-engineer`.

**Files:**
- Create: `prism_parser-main/figure_store.py`
- Modify: `prism_parser-main/app.py` (decorate figure tools; register records in `_save_plot`/`_queue_figures`)
- Modify: `prism_parser-main/config.py` (`FIGURE_RETENTION_DAYS = int(env, 30)`, `ENABLE_FIGURE_CARD_ACTIONS = env bool, True`)
- Test: `prism_parser-main/testing/test_figure_store.py`

**Interfaces:**
- Produces in `figure_store.py`:
  - `@dataclass RecordedCall(tool: str, args: dict, sources: list[Path])`
  - `current_call: ContextVar[RecordedCall | None]`
  - `records_call(tool: str, sources: Callable[[dict], list[Path]]) -> decorator`. It sets `current_call` with the bound args, minus `PRESENTATION_KEYS`, for the duration of the call.
  - `@dataclass Revision(folder: str, files: dict[str, str], presentation: dict, sha256: dict[str, str], created: float, series: list[dict])`; `series` comes from `theme.extract_series` of the publication figure.
  - `@dataclass FigureRecord(figure_id, owner, tool: str | None, args: dict, figure_index: int, presentation_original: dict, revision: int, revisions: dict[int, Revision], sources: list[dict], message: dict | None, state: str, state_since: float, created: float, theme_version: str)`
  - `create(owner: str, call: RecordedCall | None, figure_index: int, revision: Revision) -> FigureRecord`
  - `load(figure_id: str) -> FigureRecord | None`. It rejects ids that do not match `[0-9a-f]{32}`.
  - `save(record: FigureRecord) -> None`. Atomic write to `ARTIFACT_ROOT/figures/<id>/spec.json` via a temp file and `os.replace`.
  - `add_revision(record, revision: Revision) -> FigureRecord`. It keeps the last 5 revisions.
  - `sources_unchanged(record) -> bool`
  - `sweep(now: float | None = None) -> int`
- Source resolvers, in `app.py`:
  - file-based tools (`plot_raw`, `plot_fitted`, `plot_summary`): the upload named in `filename`;
  - data-table tools: the files in `_table_folder()` that `data_table.load_state` reads;
  - `render_table_image`: the same as data-table tools;
  - `render_prism_review`: none (no Customize).
- `figure_index` = position of the PNG among the tool call's PNGs.

- [ ] **Step 1:** Tests:
  - `test_roundtrip_atomic`
  - `test_load_rejects_bad_id` (`"../x"`, 31 hex)
  - `test_sources_changed_after_edit`
  - `test_sweep_removes_old`
  - `test_multi_figure_index` (Review Focus 1)
  - `test_presentation_keys_not_in_args`
  Run them; expected FAIL.
- [ ] **Step 2:** Implement and wire the records in `_save_plot`/`_queue_figures`. `turn.figure_meta[...]["figure_id"]` is set.
- [ ] **Step 3:** Add `test_customize_text_is_literal` (Review Focus 2): the title `"$x$ <script> IC₅₀"` plus 500 characters renders, is capped at 200 characters and appears literally in the SVG text.
- [ ] **Step 4:** Run `python -m pytest testing/test_figure_store.py -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: persisted figure records with recorded tool calls`.

### Task 7: Figure card, delivery and in-place actions

Implementer: `sonnet-engineer`. Task review: `opus-architect-reviewer` (security-sensitive).

**Files:**
- Create: `prism_parser-main/figure_cards.py`, `prism_parser-main/figure_actions.py`
- Modify: `prism_parser-main/app.py` (`_send_plot_inline_images` → `figure_cards.figure_card`; capture the message id from the `send_activity` receipt into the record; `_send_file_consent_cards` skips `turn.card_linked`; `on_invoke` routes `adaptiveCard/action`; `on_message` routes `activity.value` with `verb` starting `figure.` (the `Action.Submit` fallback) before the AI)
- Test: `prism_parser-main/testing/test_teams_cards.py` (from `main_2`, adapted), `prism_parser-main/testing/test_figure_actions.py`

**Interfaces:**
- `figure_cards.figure_card(record: FigureRecord, *, notice: str | None = None, busy: bool = False) -> dict`. The layout is spec §8.4:
  - **Save PNG** and **Save SVG** come first;
  - PDF, Plot data (CSV) and Provenance (JSON) are `Action.OpenUrl` actions with `mode: "secondary"` (overflow menu);
  - **Customize** (`Action.ShowCard`) holds the inputs from `CUSTOMIZE_FIELDS[record.tool]` (X and Y axis titles included), a **Series styles** container shown by `Action.ToggleVisibility` with one row per series (up to 12, ids `series_<i>_color|_hex|_marker|_filled|_linewidth`, thickness only for series whose `kinds` include `line`, colour only for bars), and **Apply** in the same card so all inputs submit;
  - then **Reset** (revision > 1) and **Refresh downloads**;
  - the footer reads `"Revision {n} · download links valid until {HH:MM} UTC"`.
  - `busy=True` shows "Updating figure…" and hides the actions.
  - `Action.Execute` carries `fallback` = the matching `Action.Submit`.
  - When `ENABLE_FIGURE_CARD_ACTIONS` is false, the card has downloads only.
- `figure_actions.CardAction(verb: str, figure_id: str, revision: int, inputs: dict)`
- `figure_actions.parse_action(data: dict) -> CardAction`. It raises `ValueError`. Verbs are `figure.customize`, `figure.reset`, `figure.refresh_downloads`.
- `figure_actions.handle(context, data: dict) -> dict`. It returns the Universal Action response body: `{"statusCode": 200, "type": "application/vnd.microsoft.card.adaptive", "value": card}`, or `{"statusCode": 200, "type": "application/vnd.microsoft.activity.message", "value": text}`.
- The invoke reply is sent as `Activity(type="invokeResponse", value=InvokeResponse(status=200, body=...))`.
- Order of checks (spec §8.5):
  - parse;
  - load (missing → "This figure is no longer available; ask the bot to plot again.");
  - owner (else "Only the person who created this figure can change it.");
  - stale revision → current card;
  - per-figure `asyncio.Lock` busy → current card with notice "Already updating".
- Refresh: synchronous; `update_activity(reply_to_id)` with `figure_card(record)` (freshly signed preview and download URLs) and the same card as the invoke reply.
- Customize/Reset:
  - Validate inputs with `Presentation.from_args` against `CUSTOMIZE_FIELDS`. On failure, reply with a message.
  - Coerce string inputs (`"1"` → `1.0`, empty → unset) before validation.
  - Set `state="updating"`; `update_activity(reply_to_id)` with `figure_card(record, busy=True)` and return the same card as the invoke reply.
  - Start an `asyncio` task: check `sources_unchanged`, then `replay(record, presentation)`.
  - `replay` runs `TOOL_FUNCTIONS[tool](**args, **presentation)` in a fresh `TurnFiles(owner)`. For `render_table_image` it sets `intent.TURN_INTENT` to `"table_image"`. It picks `figure_index` and compares the replayed `_data.csv` with the current revision's (a mismatch refuses).
  - `add_revision`, then `state="ready"`.
  - `ADAPTER.continue_conversation_with_claims(identity, reference.get_continuation_activity(), cb)`, using the invoke's `context.identity` and `context.activity.get_conversation_reference()`; `cb` calls `update_activity` with the new card. Reusing the invoke `TurnContext` after the turn fails (`Session is closed`).
  - On any failure: revert to the last ready card with a one-line notice.
- Reset uses `presentation_original`.
- At startup: records with `state="updating"`, or `updating` for more than 120 s, are reverted.

- [ ] **Step 1:** Tests:
  - `test_card_layout` (PNG/SVG first; `version` `"1.5"`; altText; no identity in data);
  - `test_flag_off_downloads_only`;
  - `test_download_card_skips_card_linked`;
  - `test_refresh_resigns_preview_and_links`;
  - `test_non_owner_refused` (Review Focus 4);
  - `test_missing_record` (Review Focus 5);
  - `test_source_changed_refused` (Review Focus 5);
  - `test_stale_revision_returns_current`;
  - `test_concurrent_click_busy`;
  - `test_customize_creates_revision_and_updates_message` (mock adapter; old revision links still valid);
  - `test_reset_uses_original`;
  - `test_restart_reverts_updating` (Review Focus 3);
  - `test_submit_fallback_routes`;
  - `test_invoke_reply_under_3s` (mock replay sleeps 5 s; reply returns first);
  - `test_string_inputs_coerced` (`"font_scale": "1.2"` accepted, `"9"` rejected; `"series_0_filled": "false"` becomes `False`);
  - `test_series_rows_from_record` (12-row cap, notice beyond 12, defaults = current style, no label text in ids);
  - `test_series_customize_figure_only` (styles registry file unchanged; other figures unaffected);
  - `test_axis_titles_on_every_chart_tool`;
  - `test_update_activity_targets_reply_to_id`.
  Run them; expected FAIL.
- [ ] **Step 2:** Implement.
- [ ] **Step 3:** Run `python -m pytest testing/test_teams_cards.py testing/test_figure_actions.py testing/test_runtime_actions.py -v`. Expected: PASS.
- [ ] **Step 4:** Commit `feat: one card per figure with in-place customize, reset and refresh`.

### Task 8: Download endpoint hardening

Implementer: `haiku-implementer`.

**Files:**
- Modify: `prism_parser-main/start_server.py` (`serve_asset`)
- Test: `prism_parser-main/testing/test_hardening.py` (append)

**Interfaces:**
- Both routes add the headers `X-Content-Type-Options: nosniff` and `Content-Security-Policy: sandbox`.
- MIME map: `.png` `image/png`, `.svg` `image/svg+xml`, `.pdf` `application/pdf`, `.csv` `text/csv; charset=utf-8`, `.json` `application/json`.
- `/exports/` keeps `Content-Disposition: attachment`.
- An invalid or expired signature returns status 403 with `text/html` body: `<p>This download link has expired. Click <b>Refresh downloads</b> on the figure card in Teams.</p>`. The body echoes no names or ids.

- [ ] **Step 1:** Tests `test_export_headers[png|svg|pdf|csv|json]`, `test_expired_link_page`, `test_tampered_sig_page`. Run them; expected FAIL.
- [ ] **Step 2:** Implement.
- [ ] **Step 3:** Run `python -m pytest testing/test_hardening.py -v`. Expected: PASS.
- [ ] **Step 4:** Commit `fix: download headers and expired-link page`.

### Task 9: Upload file-token (Microsoft deadline 2027-03-01)

Implementer: `sonnet-engineer`.

**Files:**
- Modify: `prism_parser-main/app.py` (`_download_teams_attachment`)
- Create: `prism_parser-main/file_auth.py`
- Test: `prism_parser-main/testing/test_file_auth.py`

**Interfaces:**
- `file_auth.file_token(url: str, tenant_id: str | None) -> str | None`. It gets a token for `https://<host>/.default` via `_CONNECTION_MANAGER.get_default_connection().get_access_token(...)`. Verify the signature in `microsoft_agents/authentication/msal/msal_auth.py`. Pass the tenant (`attachment.content.tenantId`, else the activity tenant) if the SDK supports it; otherwise ledger a `Ruling:`. It returns `None` on failure and never logs the token or URL.
- The GET sends `Authorization: Bearer` when a token exists. With no token and `tempauth` in the query, it sends no header. With no token and no `tempauth`, the upload is rejected with a clear message.
- Startup warning when the auth type is `ClientSecret`: "File downloads need a certificate, FIC or managed identity by 2027-03-01."

- [ ] **Step 1:** Tests (mocked SDK and aiohttp):
  - `test_bearer_sent`;
  - `test_tempauth_fallback`;
  - `test_no_token_no_tempauth_rejected`;
  - `test_token_not_logged` (caplog);
  - `test_tenant_from_attachment`.
  Run them; expected FAIL.
- [ ] **Step 2:** Implement.
- [ ] **Step 3:** Run `python -m pytest testing/test_file_auth.py testing/test_hardening.py -v`. Expected: PASS.
- [ ] **Step 4:** Commit `feat: bearer token on Teams file downloads with tempauth fallback`.

### Task 10: Gallery, docs, agent rules and skills

Implementer: `sonnet-engineer`; the lead inspects images.

**Files:**
- Create: `prism_parser-main/devTools/plot_design/render_gallery.py` (from `main_2`, trimmed to `main`'s tools), `prism_parser-main/docs/PLOT_DESIGN.md`, `prism_parser-main/docs/plot_design/ACCEPTANCE.md`, `prism_parser-main/docs/plot_design/gallery/` (before/after PNGs), `prism_parser-main/docs/MICROSOFT_TEAMS_CAPABILITIES.md`, `prism_parser-main/docs/ARTIFACT_DOWNLOADS.md`, `.claude/skills/scientific-visualization/SKILL.md`, `.claude/skills/teams-adaptive-cards/SKILL.md`
- Modify: `AGENTS.md`, `CLAUDE.md`, `prism_parser-main/AGENTS.md`, `prism_parser-main/docs/FILE_GUIDE.md`, `prism_parser-main/memories/repo/{README,architecture,bot-tools}.md`, `prism_parser-main/CHANGELOG.md`

**Content:**
- **Gallery:** every case in `testing/plot_snapshot.CASES`, in both profiles, plus long labels, ≥ 7 categories, missing values and ECx guides. "Before" images come from `git show main:` via a temporary worktree.
- **Capabilities doc:** one row per P0 feature, with the columns listed in spec §8.9 and the URLs verified in the spec. P1/P2 features are listed as "not yet evaluated". The dated follow-ups come from spec §11.
- **Rules:** the eight rules from spec §8.9.
- **Skills:**
  - Each skill has when to use, the real file paths, standards, validation commands, failure modes and acceptance.
  - Each skill names `theme.py`, `export.py`, `figure_store.py`, `figure_cards.py` and `figure_actions.py`.

- [ ] **Step 1:** Run `python prism_parser-main/devTools/plot_design/render_gallery.py`. Expected: one PNG per case and profile, `validate_layout` empty for each, printed summary.
- [ ] **Step 2:** The lead opens every gallery PNG and records the findings in `ACCEPTANCE.md`.
- [ ] **Step 3:** Write the docs, rules and skills.
- [ ] **Step 4:** Commit `docs: plot design, Teams capabilities, downloads, agent rules and skills`.

### Task 11: Verification and knowledge-map sync

Owner: lead. Final review: `opus-architect-reviewer`.

- [ ] **Step 1:** Run `cd prism_parser-main && python -m pytest`. Expected: all pass. The known order-dependent `test_chat_export.py::test_bot_exports_the_whole_chat_with_charts_and_tables` passes when run alone.
- [ ] **Step 2:** Playground replay (`devTools/playground_replay/`, bot port 3990, Playground 56250, never the user's 56150) of the prompts in `user_testing_logs/` and the figure prompts in `docs/TEAMS_TEST_PROMPTS.md`. Then click Save PNG, Save SVG, Customize (title, legend, log/linear), Reset and Refresh. The background update needs real bot credentials in the environment (`CONNECTIONS__SERVICE_CONNECTION__SETTINGS__*` from the user's `.env`, never printed); without them it is listed as "needs Teams validation". Record in `docs/ACCEPTANCE_RESULTS.md` what worked. Mobile, full width and group-chat visibility are always "needs Teams validation" (Playground limits).
- [ ] **Step 3:** Final whole-branch review: package, spec, plan, Review Focus and ledger rulings. Do not finish on anything but APPROVED, or with CHANGES_REQUIRED fixed and covered.
- [ ] **Step 4:** `/understand` incremental. Confirm `.ua/meta.json` `gitCommitHash` matches HEAD. Update project memory ([[prism-release-0-2-state]], [[visualization-modernization-scope]], [[prism-output-rules]]).
- [ ] **Step 5:** Final report in four groups: implemented and tested; implemented but needs Teams or deployment validation; dated follow-ups (RSC manifest from 2027-01-15, Azure credential); deferred (P1/P2). No push, PR or merge without the user's go-ahead.
