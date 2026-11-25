# Prism Parser operations and deployment

For a new Teams deployment, queue-backed scientific work or broader rollout, see [Teams and Azure architecture research](teams-azure-research.md). The procedures below describe the existing bot.

## Local development and verification

Run these commands from `prism_parser-main/`. Use a local virtual environment and its Python, then install the bot requirements when testing Teams. The SDK and CLI can be installed with `python -m pip install -e ".[dev,test,plot]"`.

```powershell
python -m pip install -r requirements.txt
python app.py --local
# In a separate terminal:
npx -y @microsoft/m365agentsplayground start --app-endpoint http://localhost:3978/api/messages
```

`--local` configures anonymous request handling. [app.py](../../app.py) still constructs `MsalConnectionManager` on import, so use a local SDK configuration as documented in [.env.sample](../../.env.sample). Check `GET /health` and send `/help` before testing individual commands. Use synthetic data for live model checks.

Charts use the Seaborn/Matplotlib PNG renderer only; Plotly and Kaleido were removed on 2026-11-19, so no browser is needed on the host.

For real Teams testing, use the [Teams developer environment scripts](../../devTools/TEAMS_DEV_ENVIRONMENT.md) and confirm which Bot Service endpoint they target. A dev tunnel may change the shared bot endpoint. Team app packaging is separate from web app deployment. See [manifest.json](../../appManifest/manifest.json), [build_teams_zip.py](../../devTools/build_teams_zip.py) and [sideload instructions](../../../sideloadbot%20in%20Microsoft%20Teams.md).

## Azure App Service and Bot Service topology

The repository documents Linux App Service with Python 3.11, resource group `rg-prism-parser-bot`, web app `azweb53i66j2neilcy`, and Azure Bot Service `PrismParserBot`. The documented messaging route is `https://azweb53i66j2neilcy.azurewebsites.net/api/messages`. App Service handles runtime and Oryx builds. Bot Service registers channels and forwards activities. Entra app registration supplies the bot identity. Current live resource state was not verified in this baseline. See the [deployment guide](../../deploy-to-azure.md) and [Azure runbook](../../docs/DEPLOY_README.md).

1. Check subscription, app settings, bot endpoint, runtime and startup command using the [preflight](../../deploy-to-azure.md#3-pre-flight-checklist). Retain the last known good ZIP and its revision for rollback.
2. Run `python devTools/build_zip.py` from the app directory. Inspect `devTools/build/deploy.zip` for root-level runtime files (including `bot_storage.py`), a startup script with LF line endings, forward-slash paths and production requirements. The [builder](../../devTools/build_zip.py) uses a runtime allowlist and excludes all local fixtures, uploads and logs.
3. The documented release uses `az webapp deployment source config-zip --resource-group rg-prism-parser-bot --name azweb53i66j2neilcy --src devTools/build/deploy.zip` with `SCM_DO_BUILD_DURING_DEPLOYMENT=true`.
4. App Service runs `bash startup.sh`. [startup.sh](../../startup.sh) exports `PYTHONPATH=/home/site/wwwroot` and starts `python app.py`. Use `PORT=8000` on Azure and 3978 locally by default. If the deployment request times out, check server-side build status before retrying. See [deployment troubleshooting](../../deploy-to-azure.md#13-troubleshooting).
5. Follow the verification matrix below. If the new package fails the smoke checks, follow the [rollback procedure](../../deploy-to-azure.md#10-rollback-procedure) with the retained ZIP. For Teams distribution, `python devTools/build_teams_zip.py` creates a separate manifest-and-icons ZIP at `devTools/build/PrismParser.zip`.

## Configuration, auth and failure diagnosis

[config.py](../../config.py) reads environment variables. SDK settings are under `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID`, `CLIENTSECRET` and `TENANTID`. `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT_NAME` and `AZURE_OPENAI_API_VERSION` configure model requests. The code defaults to `gpt-x.xx` and `2025-04-01-preview`. App settings can override both. `BOT_ENDPOINT` or the App Service hostname determines public asset URLs. Optional OTLP tracing instruments OpenAI calls.

App configuration feeds `MsalConnectionManager`, which is passed to `CloudAdapter` for outbound token acquisition and supplies inbound JWT audience configuration. The [deployment postmortem](../../docs/DEPLOY_README.md#bugs-fixed--root-cause-analysis) documents previously observed failures:

For multiple instances set a shared writable `PRISM_RUNTIME_ROOT` and the same random `PRISM_ASSET_SIGNING_KEY` on each instance. Without a configured key, each process makes its own and a restart invalidates its previous links. Links expire after 15 minutes. Keep runtime file retention separate. Model content capture is off by default. See [hardening](hardening.md#support-and-production-boundaries).

| Symptom | Historical fix or diagnostic |
|---|---|
| PyJWT RS256 missing cryptography | Install `cryptography` in the deployed environment. |
| Startup missing, imports fail, or 502 | Check ZIP root paths, Oryx build logs, startup command, `PYTHONPATH` and port. Build the ZIP with Python rather than Windows `Compress-Archive`. |
| Invalid JWT audience | Set client ID via the SDK connection config. Anonymous local auth does not fix production audience validation. |
| Inbound accepted but reply fails | Wire `MsalConnectionManager` into `CloudAdapter` and confirm tenant and secret. |
| Slash commands work but AI fails | Check Azure OpenAI environment settings, deployment and model/API compatibility. For documented gpt-x.xx requests omit `max_tokens` or use supported `max_completion_tokens` when needed. |
| Reply works but link fails | Verify public endpoint configuration, URL escaping and the generated file's existence. |
| Cloud build CLI times out or returns ServiceUnavailable | Check the server-side deployment status. The documented failure mode allows Oryx to continue after the CLI times out. |

## Verification matrix

| Target | What to check | Local evidence and limits |
|---|---|---|
| Parser and bot | From the app directory install `python -m pip install -e ".[bot,test]"` and run `python -m pytest`. | Regression tests use synthetic inputs. The optional local compatibility test skips on a fresh checkout. See [fixture notes](findings.md#local-fixture-restoration). |
| Playground | Run `/help`, `/info`, `/results`, a plot, an export and `/merge`; open an asset link. Test an AI request with synthetic data. | [Playground verification](playground-fixes.md#verification-log) includes actual download and a synthetic attachment Activity. |
| App Service | Confirm build completion, runtime startup and `GET /health`. Inspect redacted Oryx and application logs on failure. | Health proves HTTP liveness. |
| Authenticated Teams / Web Chat | Check inbound and outbound auth, a slash command, model call, Teams file upload, inline plot, CSV download and merge. | Live production Teams was outside the local retest. |

[CI](../../../.github/workflows/ci-cd.yml) lives at the Git root and runs from `prism_parser-main/`. The Azure App Service release is a separate manual workflow.

## Live model setting (checked 2026-11-20)

App Service `azweb53i66j2neilcy` runs code from a push deployment on 2026-05-22, with `AZURE_OPENAI_DEPLOYMENT_NAME=gpt-5.4`. That code calls Chat Completions with tools and `temperature`, which `gpt-5.6-sol` rejects. Main (`095763e`) uses the Responses API and defaults to `gpt-5.6-sol`. Change the setting only in the same release that deploys current code. The user chose to keep the live bot on gpt-5.4 for now.

## 2026-11-21 production release of 3852aa7 (two deployment pitfalls)

Deployed to `azweb53i66j2neilcy` (Basic B1, no slots) and switched `AZURE_OPENAI_DEPLOYMENT_NAME` to `gpt-5.6-sol`. Local rollback backup (git-ignored, holds secrets): `devTools/build/backup-live-20261121/` (wwwroot zip, app settings, site config, bot JSON). The May 2026 wwwroot zip is Oryx output (`output.tar.zst`), so rollback means redeploying a source zip built from the May commit.

- **New runtime module not in `devTools/build_zip.py` `RUNTIME_FILES`** crashed startup (`No module named 'chat_export'`). Fixed by adding it; `test_deployment_zip_excludes_local_prism_data` now asserts it. Add any new root-level module to the allowlist.
- **Unpinned SDK**: `microsoft-agents-*>=0.8.0` resolved to 1.9.0 on Azure, which rejects `AgentApplication(...)` as written (`requires a connection_manager`). `requirements.txt` now pins `hosting-aiohttp`, `hosting-core`, `activity` and `authentication-msal` to `==0.8.0`. Upgrade the SDK only together with an `app.py` change and a Playground retest.
- `az` CLI calls to ARM often failed with connection resets on this machine, and `az webapp deploy` reported failure while the build still ran, producing three duplicate builds. Working route: `az rest` for settings and publishing credentials, then `curl` POST of the zip to `https://<app>.scm.azurewebsites.net/api/zipdeploy?isAsync=true`, then poll `/api/deployments` until no status 0/1 remains.
- Verified after the final build: `/health` 200 and `POST /api/messages` without a token returns 401. Teams and an AI turn were not tested.

- **Second unpinned-dependency failure (same release)**: after the SDK pin, Azure still resolved `openai` to a much newer major that no longer installs `httpx`, so every AI turn failed with `ModuleNotFoundError` (health stayed 200, Teams showed "Could not complete the request"). `requirements.txt` now pins `openai==2.33.0`, `httpx`, `numpy`, `pandas`, `pydantic` and `aiohttp` to the versions tested locally. Before a release, build a clean venv from the zip's `requirements.txt` and import `ai_agent` and `app`; `/health` alone cannot catch this. The Azure OpenAI key was never the cause.

## Redeploy runbook for `azweb53i66j2neilcy` (proven 2026-11-21)

Subscription `4753cdbc-85bf-4597-918d-8ac3a02dfdf2`, resource group `rg-prism-parser-bot`, Basic B1 (no slots), bot `PrismParserBot`, Azure OpenAI resource `ms365sdk-resource` in `rg-jacques.nakkash-3133` (deployments `gpt-x.xx`, `gpt-x.xx-sol`). Live model setting is now `gpt-x.xx-sol`.

1. **Back up first** (read-only on Azure): Kudu `GET /api/zip/site/wwwroot/` with `curl`, plus `az rest` POST `.../config/appsettings/list` and `az webapp config show`. Keep it under `devTools/build/` (git-ignored). Commit only a redacted copy (see `deploy-backups/2026-11-21-live-before-3852aa7/`, which has rollback steps). Never commit app settings values for `*SECRET*`, `*API_KEY*` or `*CONNECTION_STRING*`; scan the staged diff for the real values before every push.
2. **Pre-release check** (catches what `/health` cannot): `python devTools/build_zip.py`, extract the zip, build a clean venv from the zip's `requirements.txt`, set dummy `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__*` env vars, and import `config`, `ai_agent`, `app`, `start_server`, `chat_export` and both skills. Confirm every root-level module is in `RUNTIME_FILES`.
3. **Deploy** (the `az` CLI python client often gets `ConnectionResetError` on this machine, and `az webapp deploy` can report failure while the build still runs, stacking duplicate builds): get publishing credentials with `az rest --method post --url <site>/config/publishingcredentials/list?api-version=2023-12-01`, then `curl -X POST -H "Content-Type: application/zip" --data-binary @devTools/build/deploy.zip "https://azweb53i66j2neilcy.scm.azurewebsites.net/api/zipdeploy?isAsync=true"` (expect 202). Poll `https://<app>.scm.azurewebsites.net/api/deployments` until no entry has status 0 or 1 (about 3 minutes); the newest status-4 entry is active. `SCM_DO_BUILD_DURING_DEPLOYMENT=true` is already set.
4. **Settings changes**: use `az rest` POST `.../appsettings/list`, change one key, PUT the full set back to `.../config/appsettings?api-version=2023-12-01`, and check the key count is unchanged. A settings change restarts the app. In PowerShell never name a helper `H` (alias for `Get-History`): it echoed an API key into output once.
5. **Verify**: wait 2 to 4 minutes (Oryx unpacks `output.tar.zst` on start), then `GET /health` is 200 and an unauthenticated `POST /api/messages` is 401. Then read the newest `LogFiles/*_default_docker.log` through Kudu `GET /api/logs/docker` for `Traceback` or `Prism agent or delivery unavailable`. Finally send a real AI prompt in Teams, because only Teams can sign requests.

### Bugs met in this release and their fixes

| Symptom | Root cause | Fix |
|---|---|---|
| Container restart loop, `No module named 'chat_export'` | New module missing from `RUNTIME_FILES` in `devTools/build_zip.py` | Add it; zip test asserts it |
| `AgentApplication requires a connection_manager` | Unpinned `microsoft-agents-*>=0.8.0` resolved to 1.9.0 | Pin four SDK packages to `==0.8.0` |
| Teams: "Could not complete the request or deliver its results"; `/health` 200; log says `Prism agent or delivery unavailable (ModuleNotFoundError)` | Unpinned `openai` resolved to a major that no longer installs `httpx`; pandas also floated to 3.x | Pin `openai==2.33.0`, `httpx`, `numpy`, `pandas`, `pydantic`, `aiohttp` |
| Suspected bad API key | Not the cause: Azure key returned 200 on `gpt-5.6-sol` Responses API (`2025-04-01-preview`); `.env` is local only and not deployed | None needed |

Release commits: 3852aa7 (features), 7809bb9 (packaging fixes and backup), 41c7b1c (dependency pins). Azure is on Python 3.11, so local checks on 3.13 do not prove 3.11 wheel availability; a failed Oryx build leaves the previous deployment active.
