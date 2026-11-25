---
name: teams-adaptive-cards
description: Use when changing the Teams figure card, its actions (Customize, Reset, Refresh), download links, file-upload token or any Microsoft Teams capability the bot relies on.
---

# Teams Adaptive Cards in Prism Parser

Paths are relative to the Git root; commands run from `prism_parser-main`.

## When to use

Any change to the figure card, `adaptiveCard/action` handling, signed links, download routes, the upload file token or the Teams manifest. Read [`docs/MICROSOFT_TEAMS_CAPABILITIES.md`](../../../prism_parser-main/docs/MICROSOFT_TEAMS_CAPABILITIES.md) and [`docs/ARTIFACT_DOWNLOADS.md`](../../../prism_parser-main/docs/ARTIFACT_DOWNLOADS.md) first.

## Real files

| Role | Path |
|---|---|
| Card JSON (`figure_card`) | `prism_parser-main/figure_cards.py` |
| Actions: parse, owner check, replay, lock, busy and refresh cards | `prism_parser-main/figure_actions.py` |
| Figure records, revisions, sources, sweep | `prism_parser-main/figure_store.py` |
| Theme and profiles (preview size) | `prism_parser-main/prism_extractor/plotting/theme.py` |
| Export pipeline and file validation | `prism_parser-main/prism_extractor/plotting/export.py` |
| Signed links, `turn_owner` | `prism_parser-main/bot_storage.py` |
| Asset routes and headers | `prism_parser-main/start_server.py` (`serve_asset`) |
| Upload token | `prism_parser-main/file_auth.py`, used in `prism_parser-main/app.py` |
| Invoke entry and delivery | `prism_parser-main/app.py` (`on_invoke`, `_figure_invoke`, `_queue_figures`) |
| Flag and TTLs | `prism_parser-main/config.py` (`ENABLE_FIGURE_CARD_ACTIONS`, `ASSET_TTL_SECONDS`, `FIGURE_RETENTION_DAYS`) |

## Standards

- Adaptive Card `version: "1.5"` and `msteams.width: "Full"`. Preview image at most 1024 x 1024 px and under 1 MB (Teams profile is 1024 x 704), https, no redirect.
- One card per figure with Save PNG and Save SVG (primary), PDF, data and provenance in the overflow menu (`mode: "secondary"`). A figure that has a card is never listed on the separate download card.
- Card `data` carries only `verb`, `figure_id`, `revision` and the inputs, never an identity. Inputs arrive as strings; coerce and validate on the server before any work.
- Owner is `bot_storage.turn_owner(activity)`; every action checks it and fails closed. A different user, a forged `figure_id`, a stale revision, a duplicate click and a tampered `reply_to_id` are refused.
- Reply to an invoke in under 3 s. Customize and Reset reply with a busy card, persist it with `update_activity` on the stored message id, and finish in the background through `continue_conversation_with_claims` (a full export takes 3.7 to 18.5 s). A busy card keeps Save PNG, Save SVG and Refresh.
- Links: `bot_storage.asset_url`, TTL `ASSET_TTL_SECONDS = 900` for preview and downloads. Download order of verdicts: type 404, signature 403 expired-link page, file 404. Headers `nosniff` and `Content-Security-Policy: sandbox`.
- File token: only on the `msteams` channel, `Authorization: Bearer` for `https://<host>/.default`, `tempauth` fallback until 2027-03-01; never log tokens, signed URLs, `downloadUrl` or file contents.
- Preview features sit behind `ENABLE_FIGURE_CARD_ACTIONS` (default true). Verify any new Microsoft capability in the official docs and add a row, with the URL and date, to the capabilities doc.

## Validation commands

```powershell
python -m pytest -o addopts= -q testing/test_teams_cards.py testing/test_figure_store.py testing/test_figure_actions.py testing/test_figure_exports.py testing/test_file_auth.py testing/test_hardening.py
python -m pytest
```

Then replay natural-language prompts in the Agents Playground (`devTools/playground_replay/README.md`): show the numbered prompts verbatim, report prompt then reply per turn, end with `/export-chat`, copy the HTML to the main checkout's `user_testing_logs/`.

## Failure modes

- "Something went wrong" in Teams: the invoke took longer than the budget; move work after the reply.
- Card stays on "Updating figure": the background update or its `update_activity` failed; `figure_actions.revert_updating` returns stale busy records to ready.
- Old preview image broken: links expired after 15 minutes; Refresh downloads re-signs them.
- Image missing on a card: it exceeded 1024 px, 1 MB or redirects.
- Upload 401 after 2027-03-01: no file token (client secret only, wrong channel, no service principal in the tenant).

## Acceptance

- Card tests pass; no card carries a table image or an identity.
- Card actions work in the Playground if it supports `Action.Execute`; mobile, full width and group-chat visibility are listed as "needs Teams validation" until a deployed test.
- Dated follow-ups are in the capabilities doc: manifest RSC `File.ReadSelected.User` from 2027-01-15 and a certificate, FIC or managed identity for the file token before 2027-03-01.
