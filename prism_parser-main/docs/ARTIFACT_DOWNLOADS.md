# Artifact downloads: signing, refresh, owner check, retention, headers

Every figure file the bot sends (preview, full PNG, SVG, PDF, data CSV, provenance JSON) is served from the bot's own host through a signed, expiring link. Code: `bot_storage.py` (links), `start_server.py` (routes), `figure_store.py` (records), `figure_actions.py` (refresh).

## Links

- `bot_storage.asset_url(route, turn_id, name)` returns `<BOT_ENDPOINT>/<route>/<turn_id>/<name>?exp=<unix>&sig=<hex>`. The signature is HMAC-SHA256 over `[route, turn_id, name, expires]` with `ASSET_SIGNING_KEY`.
- TTL: `DefaultConfig.ASSET_TTL_SECONDS = 900` (15 minutes) for the preview **and** for downloads. The card footer says when links expire.
- Routes: `/plots/` serves the preview inline (PNG only); `/exports/` adds `Content-Disposition: attachment` with the scientific file name.
- A link is a bearer capability for 15 minutes: anyone holding it can fetch that one file until it expires. The preview image on an older card stops loading after 15 minutes until the user clicks **Refresh downloads**.

## What the server checks, in order

`start_server.serve_asset` (R33):

1. File type unknown, or a non-PNG on `/plots/`: **404**.
2. Signature missing, malformed, tampered or expired: **403** with a small HTML page ("This download link has expired. Click Refresh downloads on the figure card in Teams."). The verdict is made before the file is looked up, so a bad link never reveals whether a file exists.
3. Valid signature, file missing or outside its turn folder (`bot_storage.authorized_asset` confines the path): **404**.

## Response headers

`X-Content-Type-Options: nosniff` and `Content-Security-Policy: sandbox` on every response, including the 403 page; `Cache-Control: private, no-store`; `Referrer-Policy: no-referrer`. MIME types: `image/png`, `image/svg+xml`, `application/pdf`, `text/csv; charset=utf-8`, `application/json` (`.html` is used by the chat export). SVG is only ever matplotlib output and is served as an attachment. Rate limiting is not implemented in P0 (known risk).

## Refresh

The card action `figure.refresh_downloads` (`figure_actions`) re-signs the links of the **current** revision and updates the card in place. Older revisions keep their own files; an old card's links still point at the revision it showed. Refresh is synchronous and works while a Customize or Reset is running (R30): while the lock is held it answers "Already updating".

## Owner check

Every card action recomputes `bot_storage.turn_owner(activity)`, the SHA-256 of `[channel_id, tenant, conversation.id, sender.id]`, and compares it with the owner stored in the figure record. A different user (including another member of a group chat), a forged `figure_id` or any missing identity is refused (fail closed). The card `data` carries only `verb`, `figure_id`, `revision` and the form inputs, never an identity. `reply_to_id` must equal the stored message id (R31), so a client cannot make the bot overwrite another message.

## Retention

- Figure records live in `ARTIFACT_ROOT/figures/<figure_id>/spec.json`, up to `KEEP_REVISIONS = 5` revisions. No token, signed URL or file content is stored in a record.
- `figure_store.sweep()` deletes record folders older than `FIGURE_RETENTION_DAYS` (default 30, environment variable of the same name) and touches only `figures/<32-hex id>`; the bot runs it at the start of `on_message` in a thread.
- Revision files sit in the turn folders that `asset_url` links point at; the sweep removes the record, not those turn folders (their cleanup is the existing runtime folder policy).

## Uploads (the other direction)

A user's Teams file upload is downloaded with `Authorization: Bearer <token for https://<host>/.default>` (`file_auth.file_token`), falling back to the `tempauth` URL until 2027-03-01. The token is requested only on the `msteams` channel (R35), because other channels can forge file attachments. The SDK's `get_access_token` has no tenant parameter, so the token is for the bot's home tenant (R34). Never log the URL, query string or token. See [MICROSOFT_TEAMS_CAPABILITIES.md](MICROSOFT_TEAMS_CAPABILITIES.md#dated-follow-ups).

## Tests

`testing/test_hardening.py` (routes, signature, headers), `testing/test_figure_store.py`, `testing/test_figure_actions.py`, `testing/test_file_auth.py`.
