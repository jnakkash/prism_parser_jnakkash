# Teams figure design system and in-place figure cards (P0) — design

Date: 2026-11-23. Status: draft for approval. Base: `main` at `0e90e13` (release 0.2).
Reference: local branch `main_2` (= `Downloads/Prism_Parser_JN_v3-main_2.zip`), design-system files only.

## 1. Intent

The Prism Parser bot should feel like a professional scientific analysis application inside Microsoft Teams:
every figure has one consistent CompanyX look, arrives as one self-contained card, can be downloaded at full
resolution (PNG, SVG) straight from that card, and can be restyled in place without new chat messages. Scientific
values must not change.

The user's full request covers three tiers (P0 core, P1 rich interaction, P2 preview platform features). This document
covers **P0 only**. P1 and P2 get their own brainstorm, design and plan later.

## 2. Decisions already made by the user

| # | Decision (2026-11-23) |
|---|---|
| D1 | Port **only the design system** from `main_2`: theme, export pipeline, titles and layout validation, figure cards with on-card downloads, gallery and baselines. Do **not** bring `main_2`'s comparison tools, heatmap, ranking, recipes, normalization or analysis bundle. |
| D2 | Download security: keep **HMAC-signed short-lived links**, bound to one figure revision, plus a **Refresh downloads** button on the same card that checks the clicking Teams user owns the figure and re-signs the links in place. No Entra sign-in on the download endpoint. |
| D4 | The card's **preview image link keeps the 15-minute TTL** too. Older cards may show a broken image until the owner clicks Refresh downloads, which re-signs the preview and all download links of the current revision. |
| D5 | Customize edits the **X and Y axis titles** on every chart (not table images or review outputs). |
| D6 | Customize edits **each legend series** of this figure: colour, marker shape, fill (filled/hollow) and, for series drawn as lines, line thickness. Bars: colour only. The change is stored **only on this figure** (its revision record); it never enters the owner's saved style registry, so other figures keep the automatic colours. |
| D3 | Customization approach **A: replay the original tool call**. A stored figure record (the PlotSpec) keeps the tool name, its validated arguments and the presentation settings; customizing changes only presentation settings and re-runs the same tool. No new generic renderer. |

## 3. Goals (P0)

1. One CompanyX visual identity for every figure `main` can draw today.
2. One export pipeline: Teams preview PNG, publication PNG (300 dpi), SVG, PDF, plotted-data CSV, provenance JSON.
3. One Adaptive Card per figure with Save PNG and Save SVG directly under the image; no figure files on the separate
   download card; no second message for a figure.
4. A persisted figure record (PlotSpec) per figure, with revisions.
5. In-place card actions: Customize, Reset, Refresh downloads (`Action.Execute`), replacing the original card.
6. Owner check on every card action; fail closed.
7. Upload download path updated for Microsoft's file-authentication change (deadline 2027-03-01).
8. Docs, coding-agent rules, two local skills, gallery, visual baselines and tests for all of the above.

## 4. Non-goals (P0)

- Dialogs / task modules, interactive explorer, HTML widgets, MCP Apps, tabs, native charts, streaming progress,
  persistent workspaces beyond the figure record, user-specific views, message extensions, native feedback, telemetry
  beyond existing logging. (P1/P2.)
- Any of `main_2`'s analytical tools (D1).
- Entra sign-in for downloads (D2). A new generic renderer or data-level PlotSpec (D3).
- Migration to the TypeScript Teams SDK or another Python SDK version.
- Editable-text SVG option (canonical path-text SVG only, as in `main_2`).
- Publishing the RSC manifest permission (only allowed from 2027-01-15; see §11).

## 5. Anti-goals (failure even if it "works")

- Any change to a raw value, fitted parameter, ECx/ICx, extrapolation flag, grouping or plotted-data CSV.
- A second card or chat message posted for a figure's downloads, a customization or a refresh.
- Downloads served as the compressed preview instead of the 300 dpi / vector file.
- A card action honoured for a user other than the figure's owner, or artifacts reachable without a valid signature.
- A colour that changes for the same category between related figures because another category was filtered out.

## 6. Constraints (verified)

- SDK: `microsoft-agents-*` 0.8.0 (Python, aiohttp). `ActivityHandler` routes `adaptiveCard/action`; an invoke reply is
  sent as an `invokeResponse` activity holding `InvokeResponse(status, body)`. `TurnContext.update_activity` exists.
- Universal Actions (Microsoft Learn, "Universal Action Model"): a 200 response of type
  `application/vnd.microsoft.card.adaptive` is shown **in place of the current card**; for older Teams clients the
  action needs `fallback: Action.Submit` and the bot must handle both.
- Invoke time budget: Teams shows "Something went wrong" when an invoke takes longer than about 10–15 s (Microsoft Q&A
  guidance; dialog submits document 5 s). Design target: reply to every invoke in **< 3 s**; long work runs after.
- Cards stay at Adaptive Card **1.5** with `msteams.width: Full` (as in `main_2`; Teams supports ≤ 1.6).
- Links: `bot_storage.asset_url(route, turn_id, name)` signs `[route, turn_id, name, expires]` with HMAC-SHA256,
  TTL `ASSET_TTL_SECONDS = 900`; `authorized_asset` validates format, expiry, signature and confinement.
  `/plots/` serves inline, `/exports/` adds `Content-Disposition: attachment`.
- Owner identity: `bot_storage.turn_owner(activity)` = SHA-256 of `[channel_id, tenant, conversation.id, sender.id]`,
  so an owner is one user in one conversation; in a group chat another member is a different owner.
- Limits: `MAX_FIGURES = 6` per turn.
- Microsoft file-auth change (announced 2026-11-20, `bots-filesv4`): bot GETs of `downloadUrl` must carry
  `Authorization: Bearer <token for https://<host>/.default>`; keep the `tempauth` fallback until 2027-03-01; the file
  token must use the bot app ID with a certificate, FIC or managed identity (not a client secret). Manifest RSC
  `File.ReadSelected.User` can only be published from 2027-01-15. Today `app.py` (~line 405) GETs `downloadUrl` with no
  token, and `config.py` reads a client secret.
- Verification rule (project memory): bot changes are verified by replaying natural-language prompts in the Agents
  Playground (`devTools/playground_replay/`, ports 3990/56250), not only pytest.

### 6.1 Compatibility research and Playground spike (2026-11-23)

Sources: Microsoft Learn (Universal Actions, cards format, cards reference, card actions, Agents Playground limits,
`bots-filesv4`), Context7 (`/microsoft/agents-for-python`), the installed SDK 0.8.0 source, and a throwaway spike bot
(SDK 0.8.0) in Agents Playground 0.2.23-alpha.

| Capability | Evidence | Result |
|---|---|---|
| Card x.xx + `Action.Execute` in Teams desktop, web, mobile | Learn: Teams hosts support schema x.xx; Universal Actions need x.xx; add `fallback: Action.Submit` | Supported |
| `Action.Execute` → `adaptiveCard/action` invoke, inputs + `data` delivered, `reply_to_id` = card message id | Spike: invoke received with `verb`, `data`, inputs, `reply_to_id` | Works (Playground) |
| Invoke reply card replaces the card in place | Learn response schema; spike: card replaced (revision 2) | Works (Playground) |
| Invoke reply only updates the **clicking** client | Learn Q&A: use `update_activity` with the original id for all clients | Use `update_activity` too |
| `update_activity` inside the invoke turn | Spike: `inturn_update_ok` | Works (Playground) |
| Update **after** the turn by reusing the turn context | Spike: `RuntimeError('Session is closed')` | Not possible |
| Update after the turn via `adapter.continue_conversation_with_claims(context.identity, ref.get_continuation_activity(), cb)` | SDK 0.8.0 has it; spike failed only on dummy credentials (`Unable to get authority configuration`) | Supported pattern; needs real bot credentials to test (Playground with real `.env`, or Teams) |
| Invoke time budget | Learn Q&A: ~10–15 s, then "Something went wrong"; dialogs 5 s | Reply immediately |
| Full export time | Spike timing: 1 panel 3.75 s, 6 panels 5.6–18.5 s full set; preview only 0.8–1.8 s | Customize/Reset cannot finish inside the invoke reply |
| `Action.OpenUrl` downloads | Spike: Save PNG fetched the full file with `Content-Disposition: attachment`; Learn: target domain must be in manifest `validDomains`, else "URL may lead to untrusted content" | Works; host already in `validDomains` |
| Overflow menu (`mode: "secondary"`) | Learn: Teams supports overflow, max 6 primary actions; spike: rendered as "…" | Use for PDF/CSV/JSON |
| `Action.ShowCard` with `Input.Text/ChoiceSet/Number` + inner `Action.Execute` | Learn + spike | Works; inputs arrive as **strings** (`"font_scale": "1"`) |
| Card image limits | Learn: inline card images ≤ 1024×1024 px, < 1 MB, PNG/JPEG/GIF, no redirects, HTTPS reachable without bot credentials | `main_2` preview (8×5.5 in @144 dpi = 1152×792) exceeds it; use **128 dpi → 1024×704** (spike rendered it) |
| Full-width cards | Learn: supported in Teams; Playground shows a warning only | Keep `msteams.width: Full` |
| Bot message size | Learn: 100 KB for bot messages | Card JSON well below |
| Playground limits | Learn: no mobile, no full width, no dialogs/SSO | Mobile and full width need Teams validation |
| SDK version | Installed 0.8.0; latest 1.9.0 | 0.8.0 has everything P0 needs; upgrading is out of scope |

Design consequences (applied below): Teams preview profile 1024×704; Customize/Reset reply with a busy card, persist
it with `update_activity` in the same turn, finish in the background through `continue_conversation_with_claims`;
Refresh stays synchronous; secondary downloads use the overflow menu; numeric/boolean inputs are coerced server-side.

## 7. Approaches considered

| Approach | Trade-off | Outcome |
|---|---|---|
| Merge all of `main_2` into `main` | Keeps comparison tools; 20 shared files to resolve | Rejected by the user (D1) |
| **A. Port design system; PlotSpec = replay of the original tool call** | Small change to scientific code; customization limited to what each tool accepts | **Chosen (D3)** |
| B. New generic renderer driven by a data-level PlotSpec | Most flexible; rewrites every plot path, high risk to scientific output | Rejected (D3) |
| Entra sign-in on downloads | Forwarded links useless; new registration redirect, session, mobile friction | Rejected (D2) |

## 8. Design

### 8.1 Visual design system (port from `main_2`)

- Add `prism_extractor/plotting/theme.py` and `prism_extractor/plotting/export.py` from `main_2` (tokens, profiles,
  `theme_context`, `Presentation`, `FigureText`, `default_text`, `apply_text`, `validate_layout`, colormaps,
  `export_figure_set`, file validators). Keep them free of Teams and Prism-container imports.
- Verified tokens: brand `#51AEE2 #47A2D4 #F9B104 #FFA60D #00023D #FFFFFF #000000`; categorical order
  `#51AEE2, #F9B104, #00023D, #FFA60D, #47A2D4, #000000`; grid `#E6E6E6`; font DejaVu Sans; min 10 pt;
  Teams profile 8×5.5 in @**128** dpi (1024×704 px, the Teams card-image limit; `main_2` used 144); publication 10×7 in
  @300 dpi (3000×2100 px); `svg.fonttype = path`, `pdf.fonttype = 42`.
- `_style.py`: replace the tab10 `COLORS` with the theme's categorical sequence; keep `MARKERS`, limits and
  `style_map` API. Similar brand colours must also differ by marker/line style (as in `main_2`).
- **Stable categories** (builder's call on mechanism, requirement fixed): a category's colour/marker is assigned from the
  sorted list of all categories in the source table or dataset **before** filtering, so filtering never recolours a
  survivor. Saved user colour overrides (`style_map` `supplied`) still win.
- Apply the theme and titles to every figure path on `main`:
  `PrismPlotter`/`_sns.py`/`_views.py` (`plot_raw`, `plot_fitted`, `plot_summary`), `skills/prism_plotting`
  (`plot_data_table`, `plot_fit_parameters`, `plot_table` incl. ECx guides, `x_padding_pct` dotted extrapolation),
  `render_table_image`, `render_prism_review` figure kinds, and the CLI (`prism_extractor/cli.py`). Port the
  matching `main_2` changes to `plotter.py`, `_sns.py`, `_views.py`, `_review.py`, `curves.py`, `grouping.py` only
  where they are presentation; any hunk that touches a calculation is excluded and noted.
- Titles/subtitles/captions are generated by `default_text` from verified context only; missing context is left out.

### 8.2 Export pipeline

Every figure goes through `export_figure_set(build, stem, folder)` where `build(profile)` re-renders from data for
each profile (no upscaling a preview). Files per figure revision:

| Role | File | Source |
|---|---|---|
| preview | `<stem>.png` | Teams profile, shown in the card |
| full | `<stem>_full.png` | publication profile, 300 dpi |
| svg / pdf | `<stem>.svg`, `<stem>.pdf` | publication profile |
| data | `<stem>_data.csv` | the exact plotted table, full precision, CSV formula-injection safe |
| provenance | `<stem>_provenance.json` | tool, validated args, presentation, revision, theme version, source file names + SHA-256, app version, timestamps |

Layout validation runs per profile; one retry on a larger canvas; issues that survive are recorded in provenance and
logged, never hidden. A failed vector format keeps the others.

### 8.3 Figure record (the PlotSpec) — new module `figure_store.py` (next to `bot_storage.py`)

```
ARTIFACT_ROOT/figures/<figure_id>/spec.json      # figure_id = uuid4().hex (opaque)
ARTIFACT_ROOT/<revision_folder_id>/<files>        # one 32-hex folder per revision, served by existing routes
```

`spec.json` (written atomically):
`figure_id, owner, created, tool, args (validated, presentation keys removed), figure_index (which of the tool's
figures), presentation_original, revision, revisions {n: {folder, files{role: name}, presentation, sha256{role},
created}}, message {activity_id, conversation reference}, theme_version, sources [{name, sha256}]`.

- Recorded when a figure is queued (`_save_plot` / `_queue_figures`). Tool name and args come from a context
  variable set by the tool dispatcher (`ai_agent` dispatch and slash commands that call the same tools). A figure with
  no recorded call (e.g., review outputs if replay is not safe) gets a card with downloads and Refresh only.
- Retention: records and revision folders older than a configurable `FIGURE_RETENTION_DAYS` (default 30) are swept
  at startup and daily; builder decides the hook. Old revisions of a live figure may be pruned to the last 5.
- Message id: captured from the `send_activity` receipt of the figure card so the card can be updated later.

### 8.4 Figure card (one per figure)

Adaptive Card 1.5, `msteams.width: Full`:

1. Context line (subtitle) — small, subtle; the title is drawn in the image, so no duplicate heading.
2. Image: hosted signed preview URL, `size: Stretch`, `altText` = title + context, `msTeams.allowExpand: true`.
3. Primary `ActionSet`: **Save PNG** (full, 300 dpi) and **Save SVG** — `Action.OpenUrl` to signed `/exports/` URLs.
4. Overflow menu (`mode: "secondary"` actions): PDF, Plot data (CSV), Provenance (JSON).
5. **Customize** (`Action.ShowCard`) with inputs relevant to the tool (§8.6) and **Apply** (`Action.Execute`,
   verb `figure.customize`).
6. **Reset** (`Action.Execute`, `figure.reset`) when revision > 1; **Refresh downloads** (`Action.Execute`,
   `figure.refresh_downloads`).
7. Footer: "Revision n · download links valid until HH:MM UTC".

`Action.Execute` actions carry `fallback: Action.Submit` with the same `data`. Card `data` holds only
`{verb, figure_id, revision}` plus inputs; never identity. Figure files are added to `TurnFiles.card_linked` so the
separate download card never repeats them (port from `main_2`); if a figure card fails to send, its files fall back to
the download card (existing behaviour). The download card remains for non-figure files only.

### 8.5 Card actions (`adaptiveCard/action` invoke, and `Action.Submit` fallback)

Handler in `app.py` `on_invoke` (new branch) → small module `figure_actions.py`:

1. Validate: verb in allowlist; `figure_id` matches `[0-9a-f]{32}`; revision int; inputs pass the tool's allowed keys
   and `Presentation.from_args` ranges. Invalid → 200 message response, no change.
2. Authorize: `turn_owner(context.activity) == spec.owner`, else 200 message "Only the person who created this
   figure can change it." Missing record → message "This figure is no longer available; ask the bot to plot again."
3. Stale: card revision ≠ stored revision → return the current revision's card (no work).
4. Concurrency: per-figure `asyncio.Lock`; a second action while one runs returns the current card with
   "Already updating".
5. `figure.refresh_downloads`: re-sign the preview image URL and all download links for the current revision (D4);
   `update_activity` on `reply_to_id` in the same turn, and return the same card as the invoke reply.
6. `figure.customize` / `figure.reset`: in the invoke turn, `update_activity` the original message (`reply_to_id`) to
   an "Updating figure…" card (current image, actions hidden) and return the same card as the invoke reply. A
   background task then replays the tool (§8.6) into revision n+1, writes files and spec, and calls
   `adapter.continue_conversation_with_claims(identity, reference.get_continuation_activity(), cb)` with the invoke's
   `context.identity` and stored conversation reference; `cb` runs `update_activity` with the new card. On failure:
   update back to revision n's card with a one-line error. Reset replays with `presentation_original`. Inputs arrive as
   strings and are coerced and validated server-side.
7. Every card change goes through `update_activity` on the original message, because an invoke reply alone updates
   only the clicking client (§6.1).
8. A download (`GET /exports/...`) never triggers analysis; it only serves a file.

Feature flag `ENABLE_FIGURE_CARD_ACTIONS` (config, default on). Off → cards show downloads only (current behaviour plus
the new layout).

### 8.6 Replay

- Replay calls `TOOL_FUNCTIONS[tool](**args, **presentation)` inside a fresh `TurnFiles` for the stored owner (so
  uploads resolve), captures the figure at `figure_index`, and discards other outputs.
- Before replay, recompute SHA-256 of each source file; any mismatch or missing file → refuse with "The source file
  changed or was removed; ask the bot to plot again." (replay must reproduce the same data).
- Presentation keys never alter selection or calculation; a test proves the replayed `_data.csv` equals the original
  byte for byte for every tool.
- Customize inputs per tool (only those the tool honours): title, subtitle, caption (`Input.Text`, ≤ 200 chars);
  **X and Y axis titles on every chart tool** (D5); legend `right | below | none`; font scale 0.8–1.6 (choice set);
  x/y scale `linear | log` and x/y limits (`Input.Number`) where the tool supports them. The allowlist lives next to
  `TOOL_FUNCTIONS`.
- **Series styles (D6).** A "Series styles" section inside the Customize card (shown with `Action.ToggleVisibility`,
  so its inputs are submitted by the same Apply) has one row per legend series, up to 12; beyond 12 the card says to
  ask in chat. Each row: colour (CompanyX six + Okabe–Ito colour-blind-safe set + black, or a typed `#RRGGBB`), marker
  (circle, square, diamond, triangle up, triangle down, cross, x, star), fill (filled/hollow) and, for line series,
  line thickness 0.5–6 pt. Rows start with the figure's current style. Input ids are by row index
  (`series_<i>_color`, ...) and map to labels stored in the revision record, never to label text. No line-style
  option: dotted stays reserved for extrapolation.
- Series styling works through artist tagging: every renderer gives each artist of a series `gid="series:<i>"`
  (points, curves, bands, bars, error bars) so one override restyles all of them and the legend that `apply_text`
  builds afterwards. Overrides live in `Presentation.series` and the revision record only; renderers never write them
  to `data_table.save_styles`. Plotted data stays byte-identical (same test as other presentation keys).

### 8.7 Upload file-token change (Microsoft deadline 2027-03-01)

- In the upload path (`app.py`, `downloadUrl` GET): acquire a token for `https://<downloadUrl host>/.default` with the
  bot's app ID through the existing MSAL connection; send `Authorization: Bearer`. Tenant: `attachment.content.tenantId`,
  else the activity tenant. If acquisition fails and the URL has `tempauth`, retry without the header (until
  2027-03-01). Never log the URL or token.
- The credential must be a certificate, FIC or managed identity: an **Azure change for the user**; the code reads
  whichever auth type `microsoft-agents-authentication-msal` is configured with (builder verifies the supported config
  keys). With only a client secret, the fallback keeps uploads working until 2027-03-01 and a startup warning says so.
- Manifest RSC `File.ReadSelected.User`: documented with the date; **not** added now (Teams rejects it before
  2027-01-15 and blocks install).

### 8.8 Download endpoint hardening

Add `X-Content-Type-Options: nosniff` and `Content-Security-Policy: sandbox` to `/plots/` and `/exports/` responses;
`/exports/` keeps `Content-Disposition: attachment` with the scientific filename; MIME types: `image/png`,
`image/svg+xml`, `application/pdf`, `text/csv`, `application/json`. SVG is only ever matplotlib output, served as an
attachment. Rate limiting is out of scope for P0 (noted risk).

### 8.9 Docs, rules, skills

- Port `docs/PLOT_DESIGN.md`, `docs/plot_design/ACCEPTANCE.md`, `devTools/plot_design/render_gallery.py`.
- New `docs/MICROSOFT_TEAMS_CAPABILITIES.md`: compatibility matrix for the P0 features with official URLs, status,
  SDK support, manifest/permission needs, clients, fallback, security, priority; P1/P2 features listed as
  "not yet evaluated".
- New `docs/ARTIFACT_DOWNLOADS.md` (signing, refresh, owner check, retention, headers).
- `AGENTS.md` / `CLAUDE.md` rules: use the central theme; every figure through `export_figure_set`; one card with
  PNG/SVG; never a second download card for a figure; in-place updates; feature flags for preview features; verify
  Microsoft capabilities in official docs.
- Local skills: `.claude/skills/scientific-visualization/SKILL.md` and `.claude/skills/teams-adaptive-cards/SKILL.md`,
  pointing at the real modules. (The other three skills in the request come with P1/P2.)
- Repo memory (`prism_parser-main/memories/repo/`) and project memory updated.

## 9. Acceptance criteria

1. Every figure path on `main` renders with the CompanyX theme; gallery generated for every plot type, preview and
   publication profiles, incl. long labels, many categories, missing values, ECx guides; images inspected.
2. For every tool, plotted-data CSVs before and after the port are identical (scientific regression).
3. One card per figure; Save PNG returns a 300 dpi PNG of the full figure; Save SVG returns a valid vector SVG;
   correct MIME and attachment filename; no second card or message.
4. Customize / Reset update the original card to revision n+1 with new links; old links still point at revision n.
5. Refresh downloads returns fresh links for the current revision in place.
6. Another user, a forged `figure_id`, a stale revision, a duplicate click, a tampered or expired signature are all
   handled as specified (tests).
7. Replay refuses when a source file changed.
8. Upload download sends a bearer token when available and falls back on `tempauth` (unit tests with mocks).
9. Full pytest suite passes from `prism_parser-main`; Playground replay of the user-log prompts shows themed figures
   with on-card downloads; card actions verified in the Playground if it supports `Action.Execute`, otherwise listed as
   "needs Teams validation".
10. Final report separates: implemented and tested; implemented, needs Teams/deployment validation; deferred.

## 10. Risks

- Agents Playground support for `Action.Execute` and `update_activity` is unverified; Teams desktop/web/mobile can only
  be checked after deployment.
- Visibility of an invoke-response card to other group-chat members (mitigated by `update_activity`).
- Replay cost: a full revision renders two profiles and three formats; slow tools may make the update take seconds
  (the card shows "Updating…").
- Links are bearer capabilities for 15 minutes (accepted in D2).
- Preview images on older cards break after 15 minutes until Refresh (accepted in D4); the footer says when links
  expire.
- Disk growth from revisions (retention sweep).

## 11. Dated follow-ups (not P0 work)

- From 2027-01-15: add `File.ReadSelected.User` (Application RSC) to `appManifest/manifest.json` and publish worldwide
  before 2027-03-01.
- Azure: give the bot a certificate, FIC or managed identity for the file token before 2027-03-01.

## 12. Calls made after the builder check (lead's calls, open to correction)

1. **Presentation parameters** are optional, model-visible parameters on each figure tool's schema (as on `main_2`:
   `**presentation` filtered through `_PRESENTATION_KEYS` and `Presentation.from_args`), so "retitle it" also works in
   chat. The card path passes the same keys. Tests assert at the tool boundary that changing only presentation keys
   leaves the figure's plotted data unchanged.
2. **Replay rule:** Customize/Reset are offered only when the figure has a recorded call. Sources include every input
   the tool reads: uploaded `.prism` files **and** stored tables/review revisions (e.g., the data table that
   `plot_data_table`/`plot_table` read, which `edit_data_table` can change). Any source hash mismatch, a missing source,
   or replayed plotted data that differs from the recorded revision → refuse with "plot again"; the card keeps
   downloads and Refresh.
3. **Plotted data / scientific regression:** the `_data.csv` is new where a tool has none today. It holds what is drawn:
   measured points, fitted-curve samples as evaluated, guide values, with columns naming series and role. The
   before/after regression compares the arrays drawn by every artist (lines, collections, bars) and every existing CSV
   output, per tool, on fixtures — not a new CSV against nothing.
4. **Expired or invalid link:** `/exports/` returns a short HTML page (403/410) saying the link expired and to use
   Refresh downloads on the card in Teams; no file names or ids echoed.
5. **Non-owners:** everyone sees the same card. Save buttons work for anyone holding a valid link (D2). Customize,
   Reset and Refresh from a non-owner get the "only the person who created this figure" message.
6. **Background update:** uses `adapter.continue_conversation` with the stored conversation reference and the stored
   message id. The spec has a `state` (`ready | updating`) with a start time; an update older than 120 s, or found
   `updating` at startup, is reverted to the last ready revision's card.
7. **Baselines:** structural tests gate pytest (theme rcParams, colour order, dimensions/dpi, `validate_layout` empty,
   valid PNG/SVG/PDF, title text). The gallery and before/after PNGs are reviewed by eye and committed; no pixel-diff
   gating. Font: DejaVu Sans that ships with matplotlib (same on Windows and Linux).
8. **Extrapolation styling:** dotted = extrapolated and the `extrapolated` table flag stay exactly as they are; only
   colour and line weight follow the theme.
9. **Slash commands** that draw figures go through the same `_save_plot`/`_queue_figures` path and record the call, so
   they get the same card and record.

## 13. Left to the builder

Module boundaries inside `app.py` vs new modules; how the dispatcher context variable is set; the retention hook;
the stable-category mechanism; gallery fixture choice; exact card wording within the rules above.
