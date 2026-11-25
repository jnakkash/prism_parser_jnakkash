# Microsoft Teams capabilities used by the bot

Compatibility matrix for the P0 figure features. Sources: Microsoft Learn (checked 2026-11-24), the installed SDK `microsoft-agents-*` 0.8.0, and a spike bot in Agents Playground 0.2.23-alpha (2026-11-23). "Playground" means observed there; Teams desktop, web and mobile are **not yet validated** and need a deployed test.

Rule: verify every Microsoft capability in the official docs before relying on it; write the URL and the date here.

## Official pages

| Short name | URL |
|---|---|
| Universal Actions overview | https://learn.microsoft.com/microsoftteams/platform/task-modules-and-cards/cards/universal-actions-for-adaptive-cards/overview |
| Work with Universal Actions (invoke, fallback) | https://learn.microsoft.com/microsoftteams/platform/task-modules-and-cards/cards/universal-actions-for-adaptive-cards/work-with-universal-actions-for-adaptive-cards |
| Card formatting (images, full width, Stageview) | https://learn.microsoft.com/microsoftteams/platform/task-modules-and-cards/cards/cards-format |
| Types of cards (image limits, Adaptive Card versions) | https://learn.microsoft.com/microsoftteams/platform/task-modules-and-cards/cards/cards-reference |
| Card actions | https://learn.microsoft.com/microsoftteams/platform/task-modules-and-cards/cards/cards-actions |
| Agents Playground limits | https://learn.microsoft.com/microsoftteams/platform/toolkit/debug-your-agents-playground |
| Send and receive files (file token) | https://learn.microsoft.com/microsoftteams/platform/bots/how-to/bots-filesv4 |

## P0 matrix

Priority: P0 = built in this change. All P0 rows are behind `ENABLE_FIGURE_CARD_ACTIONS` (default on) except the preview image, download links and upload token.

| Feature | Official page | Status | SDK 0.8.0 | Manifest / permission | Clients | Fallback | Security | Priority |
|---|---|---|---|---|---|---|---|---|
| Adaptive Card x.xx | Types of cards | Supported (Teams mobile supports up to x.xx) | Attachment content | none | desktop, web, mobile; Playground renders | none needed | no secrets in card | P0 |
| Full-width card (`msteams.width: "Full"`) | Card formatting | Supported in Teams; Playground shows a warning only | card JSON | none | Teams (test narrow widths); not in Playground | card renders narrower | none | P0 |
| Inline preview image (<= 1024 x 1024 px, < 1 MB, https, no redirect, no bot credentials) | Types of cards | Supported; Teams profile is 1024 x 704 | `Image` element | host in `validDomains` | all | broken image after link expiry: Refresh | signed link, 15 min | P0 |
| `Action.OpenUrl` downloads | Card actions | Works in Playground; target domain must be in `validDomains` else "URL may lead to untrusted content" | card JSON | `validDomains` holds the bot host | all | none | signed link, attachment header | P0 |
| Overflow menu (`mode: "secondary"`) | Card actions | Works in Playground (max 6 primary actions) | card JSON | none | Teams | actions listed as primary | none | P0 |
| `Action.Execute` and `adaptiveCard/action` invoke | Work with Universal Actions | Works in Playground; Teams not validated | `ActivityHandler` routes the invoke | none | Teams desktop, web, mobile (schema x.xx) | `fallback: Action.Submit` handled by the same code path | owner, `figure_id`, revision checked; fail closed | P0 |
| Invoke reply replaces the card in place | Universal Actions overview | Works in Playground; updates only the clicking client | `InvokeResponse` | none | Teams | `update_activity` on the original id (also used) | n/a | P0 |
| `update_activity` for all viewers | SDK source, spike | Works inside the invoke turn; not after the turn on the same context ("Session is closed") | `TurnContext.update_activity` | none | all | none | `reply_to_id` must equal the stored id (R31) | P0 |
| Background update after the reply | spike, SDK source | Pattern supported: `continue_conversation_with_claims` | yes | none | all | busy card stays | needs real bot credentials; untested without them | P0 |
| `Action.ShowCard` with `Input.*` and inner `Action.Execute` | Card actions, spike | Works in Playground; inputs arrive as strings and are coerced server-side | card JSON | none | Teams | none | every input validated before work | P0 |
| Invoke time budget | Microsoft Q&A guidance | about 10 to 15 s before "Something went wrong"; design target < 3 s | n/a | n/a | Teams | long work after the reply | n/a | P0 |
| File download with bearer token | Send and receive files | Required by 2027-03-01; `tempauth` fallback until then | `MsalAuth.get_access_token` (no tenant parameter, R34) | RSC `File.ReadSelected.User` from 2027-01-15 | msteams channel only (R35) | `tempauth` URL | never log URL or token | P0 |

## Not yet evaluated (P1 / P2)

Task modules or dialogs for Customize, stage view beyond `allowExpand`, Adaptive Card `refresh` with `userIds`, per-user card views, SSO, message extensions, meeting side panel, Teams mobile validation of every row above, Agents SDK 1.x upgrade (installed 0.8.0, latest 1.9.0), rate limiting of the download routes.

## Dated follow-ups

- **2027-01-15**: Teams accepts the RSC permission. Add `File.ReadSelected.User` (Application RSC) under `authorization.permissions.resourceSpecific` in `appManifest/manifest.json` and publish it worldwide before **2027-03-01**. Adding it earlier makes Teams reject the manifest and blocks install.
- **Before 2027-03-01 (Azure change)**: give the bot app registration a certificate, federated identity credential (FIC) or managed identity for the file token. A client secret is not enough for the file token. `file_auth.warn_if_client_secret` logs a startup warning while a secret is configured. Until then the `tempauth` fallback keeps uploads working.
- **2027-03-01**: `downloadUrl` and `uploadUrl` lose `tempauth` and return HTTP 401 without a token.

## Design notes (verified by spike, 2026-11-23)

- Teams card previews: 128 dpi gives 1024 x 704; the earlier 144 dpi (1152 x 792) exceeded the image limit.
- A full export takes 3.7 to 18.5 s, so Customize and Reset always finish in the background.
- Playground cannot show mobile, full width or dialogs; those need Teams.
