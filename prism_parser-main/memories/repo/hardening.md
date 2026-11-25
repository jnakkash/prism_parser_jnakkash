# Bot hardening, errors and verification

Worktree changes on 2026-11-17 address the backlog identified in [findings](findings.md#open-issues-and-priorities). Baseline probes used synthetic inputs and the local HTTP server.

## Download links and concurrent turns

**Baseline evidence:** The first of two overlapping exports could lose its download card when the next turn cleared the pending list. `/exports/summary.json` looked up a shared filename without checking ownership or intent. Shared upload paths also made one user's file visible to other users.

**Fix and connections:** [app.py](../../app.py) keys the chat owner by channel, tenant, conversation and sender. [bot_storage.py](../../bot_storage.py) provides a TurnFiles context with a private upload directory, a random artifact directory per turn and independent pending lists. Same-owner turns serialize in-process. The context propagates into slash and AI workers. The bot mints 15-minute HMAC links covering route, turn, filename and expiry. [start_server.py](../../start_server.py) verifies the signature and file containment before serving an asset. Links can be used by the recipient's browser or Teams image renderer without a bot JWT. Legacy unsigned URLs fail, and old consent cards no longer accept caller-supplied file paths or remote upload destinations.

## File paths, download limits and archive format

**Baseline evidence:** An absolute out-of-catalog path returned parsed metadata. ZIP traversal and over-budget fixtures produced no error. A restored binary PZF failed with `BadZipFile: File is not a zip file`. The Teams transfer read the full remote body before the final size check.

**Fix and connections:** The bot resolves filenames within the current owner's upload directory and the trusted sample directory. Uploads stream to an unpublished temporary file, enforce a 50 MiB limit even without Content-Length, validate ZIP metadata, then replace the destination atomically. In [base.py](../../prism_extractor/extractors/base.py), archive validation rejects unsafe or duplicate members, symlinks, encryption, over 20,000 members, and more than 512 MiB of expanded content. It requires root `document.json`. [DataExtractor](../../prism_extractor/extractors/data.py) and [AnalysisExtractor](../../prism_extractor/extractors/analysis.py) also validate archive metadata identifiers before using them as path components. The bot advertises ZIP-based `.prism` only. For binary PZF, save a modern `.prism` copy in GraphPad Prism.

## Package, telemetry and repeated parsing

**Baseline evidence:** The deployment ZIP test found the local scientific file in the package. The trace opt-in test saw `true` with no environment setting, and the parse-count test observed two extractions for one bot tool request.

**Fix and connections:** [build_zip.py](../../devTools/build_zip.py) packages an explicit runtime allowlist plus Python SDK source. It excludes development dependencies, uploads and local data. [ai_agent.py](../../ai_agent.py) honors the existing trace environment setting and defaults content capture to off. [PrismParser.summarize](../../prism_extractor/parser.py) builds counts from an already parsed document. The slash router runs blocking work in a worker and the bot serializes figure rendering.

## Tests and workflow discovery

**Baseline evidence:** The test suite parsed an ignored scientific fixture during import, and the workflow definitions were below the Git root. The dormant Sphinx job referenced a project without a configured Sphinx site.

**Fix and connections:** [Synthetic tests](../../testing/conftest.py) generate their own archives; the local fixture compatibility test skips if its private input is absent. [Root CI](../../../.github/workflows/ci-cd.yml) tests Python x.xx–x.xx from the app directory, compiles the bot, runs pytest with coverage and checks the deployment build. It retains the opt-in PyPI release path. [Hardening tests](../../testing/test_hardening.py) exercise parser limits, package contents, trace defaults, HTTP signatures and concurrent turns.

## Verification log

- The baseline run showed the expected path, count, ZIP and packaging failures. The first concurrent-turn probe also exposed a missing service URL in the synthetic Activity; the corrected test uses the SDK-required field and valid replies.
- The full local suite returned **15 passed**. It includes two overlapping turns with separate downloadable exports, rejection of absent, tampered and expired signatures, a private upload with a chunked body larger than the limit and a Bot Framework HTTP Activity followed by successful downloads of both card assets.
- The fixture-free staging copy returned **14 passed, 1 skipped**. The only skip was the optional restored scientific file. The deployment ZIP built successfully and its 26 runtime entries excluded fixtures, environment files and local uploads.
- A separate compatibility sweep recovered all 130 result tables from nine restored modern Prism archives. None of the live Azure deployment settings were changed.

## Support and production boundaries

Signed links are short-lived bearer grants; anyone a recipient forwards one to can use it until it expires. Local storage and conversation history are not distributed services. Multi-worker deployments need a shared writable `PRISM_RUNTIME_ROOT` and the same `PRISM_ASSET_SIGNING_KEY` on every worker for signed URLs to work across workers. Configure storage retention separately from link expiry.

The SDK exposes result-sheet tables for supported modern archives. Typed fit summaries and fitted curves still require supported nonlinear regression results and the applicable parameters. Serving additional analysis models or decoding binary PZF would require representative formats and separate support work.

## Identity, styles, review persistence and delivery counts (2026-11-21)

- **Observation identity.** `observation_id = "obs-" + sha1(file sha256 | sheet | dataset | replicate | row ordinal)[:16]`: independent of file order and annotations. `table.attrs` carries `rules_version` (built-in plus user rules), `revision` (file contents + rules + `PARSER_VERSION`). State (`.prism-table-rules.json`) stores fingerprints and the revision per owner folder; a replaced file is detected by content and the result warns "Source file changed since the last build". No download URL is stored.
- **Styles.** `.prism-style-map.json` (owner folder) keeps `{color_by: {"order": [...]}}`; a category keeps its colour/marker/line across filters, new categories and restarts. Every category of the table is registered before filtering.
- **Review state.** `WorkflowStore` is process memory only: one draft per owner, 30 min, 64 owners. It does not survive a restart or a second instance (Azure runs one B1 instance); the user regenerates the review. `open()` returns the existing draft when files and proposal are identical (same revision, delivery and confirmations); a changed proposal gets a new revision and clears confirmations. Re-confirming the same decision of the same revision is idempotent; other or expired revisions are rejected; delivery of the full proposal is still required first.
- **Figures.** `_queue_figures` validates PNGs, applies the per-turn limit, recomputes status (zero queued is `failed`, fewer is `partial`) and records counts in `TurnFiles.figures`. `_send_plot_inline_images` sends each card in its own try/except; every PNG still goes to the download card; `delivery_summary` reports "N of M submitted" and never claims the user viewed an image.
