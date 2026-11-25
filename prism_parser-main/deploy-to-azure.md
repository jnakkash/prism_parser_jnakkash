# Prism Parser Bot — Azure Deployment Plan

> **Version**: 1.3 · **Date**: May 4, 2026  
> **Status**: DEPLOYED & VERIFIED (v4.0.0 with gpt-5.4, health endpoint hardened)  
> **Last successful deploy**: May 4, 2026  
> **Model upgrade**: gpt-4o → gpt-5.4 verified May 3, 2026 · Function calling verified July 2, 2026

---

## Table of Contents

1. [Overview & Current State](#1-overview--current-state)
2. [Azure Resource Inventory](#2-azure-resource-inventory)
3. [Pre-Flight Checklist](#3-pre-flight-checklist)
4. [Build & Package](#4-build--package)
5. [Deploy](#5-deploy)
6. [Verification & Testing](#6-verification--testing)
7. [Post-Deployment Hardening](#7-post-deployment-hardening)
8. [Production Readiness Checklist](#8-production-readiness-checklist)
9. [Known Issues & Mitigations](#9-known-issues--mitigations)
10. [Rollback Procedure](#10-rollback-procedure)
11. [Future Improvements](#11-future-improvements)
12. [Architecture Overview](#12-architecture-overview)
13. [Troubleshooting](#13-troubleshooting)
14. [Local Development](#14-local-development)
15. [Related Documentation](#15-related-documentation)
16. [May 4, 2026 Deployment Session — End-to-End Walkthrough](#16-may-4-2026-deployment-session--end-to-end-walkthrough)

---

## 1. Overview & Current State

**Project**: Prism Parser Bot v4.0.0 — Microsoft 365 Agents SDK (Python v0.8.0) bot that parses GraphPad Prism `.prism` files using an AI agent powered by Azure OpenAI gpt-5.4 with 20 tool functions.

**This is NOT a greenfield deployment.** All Azure resources were provisioned and verified working as of March 22, 2026. This plan focuses on:

1. Verifying nothing has drifted or expired since last deployment
2. Building and deploying updated code cleanly
3. Adding monitoring/observability that was missing
4. Documenting the process for repeatability

**Tech Stack**:
- Microsoft 365 Agents SDK (Python) v0.8.0 + MSAL Auth
- Azure OpenAI gpt-5.4 (function-calling, 20 tools)
- aiohttp async web server with JWT middleware
- OpenTelemetry tracing (OTLP)
- Python 3.11 on Azure (3.13.5 local)

### Change Log

| Date | Change | Details |
|------|--------|---------|
| Mar 22, 2026 | Initial deployment | All resources provisioned, gpt-4o, verified working |
| May 3, 2026 | Model upgrade | gpt-4o → gpt-x.xx (GlobalStandard, 100K TPM) |
| May 3, 2026 | API version | 2024-12-01-preview → 2025-04-01-preview |
| May 3, 2026 | Code updates | config.py, ai_agent.py, app.py, .env updated |
| May 3, 2026 | App Service config | Env vars AZURE_OPENAI_DEPLOYMENT_NAME + API_VERSION updated |
| May 3, 2026 | Model verified | gpt-5.4 chat completion + function calling tested OK |
| Jul 2, 2026 | v1.2 doc update | Added architecture diagram, troubleshooting, local dev, cross-refs; fixed .venv paths; verified function calling with gpt-5.4 |
| **May 4, 2026** | **v1.3 full redeployment** | **3 deploy attempts, 2 critical bugs fixed (CRLF startup.sh, JWT health endpoint), Always On + health probe configured, deploy.zip 5.5MB/40 files** |

---

## 2. Azure Resource Inventory

**Subscription**: `4753cdbc-85bf-4597-918d-8ac3a02dfdf2`  
**Resource Group**: `rg-prism-parser-bot` (East US)

| # | Resource | Name | Type | SKU/Tier | Status |
|---|----------|------|------|----------|--------|
| 1 | App Service | `azweb53i66j2neilcy` | Microsoft.Web/sites | Basic B1 | ✅ Running |
| 2 | App Service Plan | `azasp53i66j2neilcy` | Microsoft.Web/serverFarms | Basic | ✅ Active |
| 3 | Bot Service | `PrismParserBot` | Microsoft.BotService | F0 (Free) | ✅ Active |
| 4 | Application Insights | `azai53i66j2neilcy` | Microsoft.Insights | — | ✅ Active |
| 5 | Log Analytics | `azlog53i66j2neilcy` | Microsoft.OperationalInsights | — | ✅ Active |
| 6 | Managed Identity | `azid53i66j2neilcy` | Microsoft.ManagedIdentity | — | ✅ Active |
| 7 | Smart Detection | Application Insights Smart Detection | microsoft.insights/actiongroups | — | ✅ Active |

**External Resources** (not in resource group):
- **Azure OpenAI**: `ms365sdk-resource` (East US 2, kind: AIServices) — 3 deployments:
  - `gpt-x.xx` — GlobalStandard, 100K TPM, 1000 RPM (**active**, upgraded May 3, 2026)
  - `gpt-4o` — GlobalStandard, 225K TPM (fallback)
  - `gpt-5-chat-1` — GlobalStandard, 500K TPM (fallback)
- **Bot Registration**: Bot ID `c357e3c1-0430-4d7a-83ee-e96f917ec2bf` (SingleTenant)
- **Tenant**: `c30c9ce1-2564-4ea1-b811-b879d0c85ca4`
- **Messaging Endpoint**: `https://azweb53i66j2neilcy.azurewebsites.net/api/messages`

> ℹ️ **Model Policy**: Our production model is **gpt-5.4**. `gpt-5.4-pro` is NOT available in East US 2 and is **not needed** — no upgrade is planned.

> 🔒 **Azure Resource Policy**:
> - **Do NOT delete any Azure resources** — all existing resources must be preserved.
> - **Do NOT create any new resource groups** — use only existing resource groups.
> - These policies apply to all resources across all subscriptions and resource groups.

**Orphaned Resources** (separate resource group):
- `rg-prism-parser` contains `plan-prism-parser` App Service Plan — **do not delete**. We may need to reference this App Service Plan for SKU/cost info when we set up autoscaling in the future.

**Estimated Monthly Cost**:
| Resource | ~Cost/mo |
|----------|----------|
| Basic B1 App Service Plan | $13 |
| Azure OpenAI gpt-5.4 | Pay-per-token |
| Application Insights | Free tier (up to 5GB/mo) |
| Bot Service (F0) | Free |
| **Total (base)** | **~$13 + token usage** |

---

## 3. Pre-Flight Checklist

Run these commands from PowerShell **before** deploying.

### 3.1 Verify Azure CLI Authentication

```powershell
az account show --query "{name:name, id:id, state:state}" -o table
```

**Expected**: Subscription `4753cdbc-85bf-4597-918d-8ac3a02dfdf2` in `Enabled` state.

If wrong subscription:
```powershell
az account set --subscription "4753cdbc-85bf-4597-918d-8ac3a02dfdf2"
```

### 3.2 Verify App Service Health

```powershell
az webapp show -g rg-prism-parser-bot -n azweb53i66j2neilcy --query "{state:state, kind:kind, url:defaultHostName}" -o table
```

**Expected**: `state=Running`, `kind=app,linux`, `url=azweb53i66j2neilcy.azurewebsites.net`

### 3.3 Verify Bot Service

```powershell
az bot show -g rg-prism-parser-bot -n PrismParserBot --query "{endpoint:properties.endpoint, msaAppId:properties.msaAppId}" -o json
```

**Expected**: Endpoint = `https://azweb53i66j2neilcy.azurewebsites.net/api/messages`, msaAppId = `c357e3c1-0430-4d7a-83ee-e96f917ec2bf`

### 3.4 Check Client Secret Expiry ⚠️ CRITICAL

```powershell
az ad app credential list --id c357e3c1-0430-4d7a-83ee-e96f917ec2bf --query "[].{keyId:keyId, displayName:displayName, endDateTime:endDateTime}" -o table
```

**Action**: If `endDateTime` is past or within 30 days:
```powershell
# Create new secret (1 year validity)
az ad app credential reset --id c357e3c1-0430-4d7a-83ee-e96f917ec2bf --years 1 --query "{password:password, endDateTime:endDate}" -o json

# Update App Service setting with new secret
az webapp config appsettings set -g rg-prism-parser-bot -n azweb53i66j2neilcy --settings "CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET=<new-secret>"
```

### 3.5 Verify App Settings

```powershell
az webapp config appsettings list -g rg-prism-parser-bot -n azweb53i66j2neilcy --query "[].{name:name}" -o table
```

**Required settings** (all must be present):

| Setting | Value |
|---------|-------|
| `SCM_DO_BUILD_DURING_DEPLOYMENT` | `true` |
| `PORT` | `8000` |
| `PYTHONPATH` | `/home/site/wwwroot` |
| `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID` | `c357e3c1-0430-4d7a-83ee-e96f917ec2bf` |
| `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET` | (secret) |
| `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID` | `c30c9ce1-2564-4ea1-b811-b879d0c85ca4` |
| `AZURE_OPENAI_ENDPOINT` | `https://ms365sdk-resource.openai.azure.com/` |
| `AZURE_OPENAI_API_KEY` | (key) |
| `AZURE_OPENAI_DEPLOYMENT_NAME` | `gpt-5.6-sol` |
| `AZURE_OPENAI_API_VERSION` | `2025-04-01-preview` |

If any are missing, add them:
```powershell
az webapp config appsettings set -g rg-prism-parser-bot -n azweb53i66j2neilcy --settings "SETTING_NAME=value"
```

### 3.6 Verify Application Insights Connection

```powershell
az monitor app-insights component show -g rg-prism-parser-bot -a azai53i66j2neilcy --query "connectionString" -o tsv
```

If `APPLICATIONINSIGHTS_CONNECTION_STRING` is NOT in App Settings, add it:
```powershell
$aiConnStr = az monitor app-insights component show -g rg-prism-parser-bot -a azai53i66j2neilcy --query "connectionString" -o tsv
az webapp config appsettings set -g rg-prism-parser-bot -n azweb53i66j2neilcy --settings "APPLICATIONINSIGHTS_CONNECTION_STRING=$aiConnStr"
```

### 3.7 Verify Startup Configuration

```powershell
az webapp config show -g rg-prism-parser-bot -n azweb53i66j2neilcy --query "{startupFile:appCommandLine, pythonVersion:linuxFxVersion}" -o table
```

**Expected**: `startupFile=bash startup.sh` (or `startup.sh`), `pythonVersion=PYTHON|3.11`

If startup command is not set:
```powershell
az webapp config set -g rg-prism-parser-bot -n azweb53i66j2neilcy --startup-file "bash startup.sh"
```

### 3.8 Local Smoke Test

```powershell
cd "C:\Users\Jacques Nakkash\Documents\python\prism_parser_JN\prism_parser-main"
.\.venv\Scripts\Activate.ps1
python -c "from prism_extractor import PrismParser; p = PrismParser(); print('OK')"
python -c "import ai_agent; print(f'{len(ai_agent.TOOLS)} tools defined')"
```

**Expected**: `OK` and `20 tools defined`

### 3.9 Verify gpt-5.4 Model Connectivity

```powershell
python -c "
from dotenv import load_dotenv; load_dotenv(); import os
from openai import AzureOpenAI
client = AzureOpenAI(azure_endpoint=os.environ['AZURE_OPENAI_ENDPOINT'], api_key=os.environ['AZURE_OPENAI_API_KEY'], api_version=os.environ['AZURE_OPENAI_API_VERSION'])
resp = client.chat.completions.create(model=os.environ['AZURE_OPENAI_DEPLOYMENT_NAME'], messages=[{'role':'user','content':'ping'}], temperature=0.3, max_completion_tokens=10)
print(f'Model: {resp.model}, Response: {resp.choices[0].message.content}')
"
```

**Expected**: Model `gpt-5.4-2026-03-05` responds successfully.

> ⚠️ **IMPORTANT**: gpt-5.4 does **NOT** support the `max_tokens` parameter. You must use `max_completion_tokens` instead or omit it entirely. The production `ai_agent.py` does not set either, so no issue there.

---

## 4. Build & Package

### 4.1 Build the Deployment ZIP

```powershell
cd "C:\Users\Jacques Nakkash\Documents\python\prism_parser_JN\prism_parser-main"
.\.venv\Scripts\Activate.ps1
python devTools/build_zip.py
```

**Expected output**: `devTools/build/deploy.zip` containing the allowlisted runtime and SDK files. Local `.prism` files are excluded.

> ⛔ **NEVER use PowerShell `Compress-Archive`** — it creates backslash path separators that break Linux.
> 
> The `build_zip.py` script automatically:
> - Strips dev-only packages from requirements.txt
> - Converts all `.sh` files to LF line endings (prevents CRLF bug on Linux)
> - Uses forward slashes for all paths (Linux-compatible)
> - Includes `.prism` test files from `testing/` directory

### 4.2 Validate ZIP Contents

```powershell
python -c "
import zipfile
with zipfile.ZipFile('devTools/build/deploy.zip') as z:
    names = z.namelist()
    required = ['app.py', 'ai_agent.py', 'config.py', 'start_server.py', 'startup.sh', 'requirements.txt', 'analyze_prism.py']
    for f in required:
        status = '✅' if f in names else '❌ MISSING'
        print(f'{status} {f}')
    prism_ext = [n for n in names if n.startswith('prism_extractor/')]
    print(f'✅ prism_extractor/ files: {len(prism_ext)}')
    test_files = [n for n in names if n.endswith('.prism')]
    print(f'✅ .prism test files: {len(test_files)}')
    # Verify no dev-only packages
    with z.open('requirements.txt') as f:
        reqs = f.read().decode()
        if 'agent-framework' in reqs:
            print('❌ Dev-only package in requirements.txt!')
        else:
            print('✅ No dev-only packages')
    print(f'Total files: {len(names)}')
"
```

**Expected**: All required files present, prism_extractor/ populated, no dev-only packages.

### 4.3 Verify requirements.txt Completeness

These packages **must** be in the deployed `requirements.txt`:

| Package | Why |
|---------|-----|
| `microsoft-agents-hosting-aiohttp>=0.8.0` | M365 Agents SDK |
| `microsoft-agents-authentication-msal>=0.8.0` | MSAL auth |
| `aiohttp` | HTTP server |
| `cryptography>=42.0.0` | PyJWT RS256 (implicit dep) |
| `openai>=1.30.0` | Azure OpenAI SDK |
| `pandas` | DataFrame operations |
| `pydantic` | Data models |
| `python-dotenv` | Local .env loading |
| `tabulate` | Table formatting |
| `matplotlib` | Plotting backend |
| `seaborn` | Plotting backend |
| `opentelemetry-*` | Tracing |

---

## 5. Deploy

### 5.1 Deploy the ZIP

```powershell
az webapp deployment source config-zip `
  --resource-group rg-prism-parser-bot `
  --name azweb53i66j2neilcy `
  --src devTools/build/deploy.zip
```

**Expected**: JSON response with `"complete": true` and `"active": true`.

> ⚠️ **CLI Timeout is Normal**: The `config-zip` command counts build time + startup time together. With a full `pip install` (~584s) + zstd compression + container restart, the CLI frequently times out with `"ServiceUnavailable"`. **This does NOT mean the deployment failed.** The build continues on the server. See Section 5.3 for how to monitor.

> 💡 **Alternative (fire-and-forget)**: Use `az webapp deploy` with `--async true` to avoid the timeout entirely:
> ```powershell
> az webapp deploy -g rg-prism-parser-bot -n azweb53i66j2neilcy `
>   --src-path devTools/build/deploy.zip --type zip --async true
> ```
> **Note**: If a previous deployment is still building, this will fail with "Another deployment is in progress." Wait for it to finish.

### x.xx Monitor Build Progress

The Oryx build pipeline runs on the SCM (Kudu) site. Monitor it via the deployment API:

```powershell
# Check deployment status (status 4 = success, 1 = building, 3 = failed)
python -c "
import urllib.request, base64, subprocess, json
user = subprocess.check_output('az webapp deployment list-publishing-credentials -g rg-prism-parser-bot -n azweb53i66j2neilcy --query publishingUserName -o tsv', shell=True).decode().strip()
pwd = subprocess.check_output('az webapp deployment list-publishing-credentials -g rg-prism-parser-bot -n azweb53i66j2neilcy --query publishingPassword -o tsv', shell=True).decode().strip()
auth = base64.b64encode(f'{user}:{pwd}'.encode()).decode()
req = urllib.request.Request('https://azweb53i66j2neilcy.scm.azurewebsites.net/api/deployments/latest')
req.add_header('Authorization', f'Basic {auth}')
d = json.loads(urllib.request.urlopen(req).read().decode())
print(f'status: {d[\"status\"]} | complete: {d[\"complete\"]} | active: {d[\"active\"]}')
print(f'status_text: {d[\"status_text\"]}')
"
```

**Status codes**: `1` = Building, `3` = Failed, `4` = Success

**Watch logs in real-time**:
```powershell
az webapp log tail -g rg-prism-parser-bot -n azweb53i66j2neilcy --timeout 120
```

**Watch for in build logs**:
- ✅ `Running pip install` or `Running uv pip install` (~206s for full install)
- ✅ `uv pip install done in XXX sec(s)`
- ✅ `Build script snippets done in XXX sec(s)` (~584s total)
- ✅ `Using zstd for compression` → `Total execution done in XXX sec(s)` (~833s total)
- ❌ `ModuleNotFoundError` → missing package in requirements.txt
- ❌ `SyntaxError` → Python 3.11 vs 3.13 incompatibility

**Watch for in container startup**:
- ✅ `Found build manifest file at '/home/site/wwwroot/oryx-manifest.toml'` (means build succeeded)
- ✅ `zstd tar Successfully extracted` → packages unpacked to `/tmp/` (~44s)
- ✅ `Using packages from virtual environment antenv` → virtualenv activated
- ✅ `Site startup probe succeeded after XXX seconds` (~121s)
- ✅ `Site started.` → ✅ **Fully running**
- ❌ `bash: startup.sh: No such file or directory` → build NOT yet finished deploying (wait and retry, or check for CRLF issue)
- ❌ `ContainerTimeout` → container didn't start in 230s (usually just means it's still starting; the next retry succeeds)

### 5.3 Wait for Container Startup

The full deployment timeline (measured May 4, 2026):

| Phase | Duration | Total Elapsed |
|-------|----------|---------------|
| ZIP upload + submodule update | ~10s | 10s |
| Oryx build (pip/uv install) | ~206s | 216s |
| Build script finalization | ~378s | 584s |
| zstd compression | ~249s | 833s |
| Container restart + cert update | ~90s | ~15 min |
| zstd extraction | ~44s | ~16 min |
| App startup (Python + aiohttp) | ~5s | ~16 min |
| Warmup probe | ~121s | **~18 min total** |

> The `ContainerTimeout` error (230s limit) is **expected** during the first container start if the build just finished. The platform auto-retries, and the second attempt typically succeeds because the build artifacts are already in place.

### 5.4 Verify Deployment Completed

```powershell
# Check the docker log for "Site started."
curl -s https://azweb53i66j2neilcy.azurewebsites.net/health
```

**Expected**: HTTP 200 with body `OK`

If still 503, check docker logs:
```powershell
az webapp log download -g rg-prism-parser-bot -n azweb53i66j2neilcy --log-file logs.zip
# Inspect LogFiles/*docker.log for "Site started." or error messages
```

---

## 6. Verification & Testing

### 6.1 Health Check

```powershell
curl https://azweb53i66j2neilcy.azurewebsites.net/health
```

**Expected**: HTTP 200 with body `OK`

> The `/health` endpoint bypasses JWT middleware (via `selective_jwt_middleware` in `start_server.py`). This allows Azure App Service health probes and external monitoring to verify the app is running without a Bot Framework JWT token.

If 502/503: Check logs — the app may still be starting (warmup probe takes ~121s). Wait 2-3 minutes and retry.

### 6.2 Check Application Logs

```powershell
az webapp log tail -g rg-prism-parser-bot -n azweb53i66j2neilcy --timeout 30
```

**Expected**: No Python exceptions, server running on port 8000.

### 6.3 Bot Framework Test

**Option A**: Microsoft 365 Agents Playground (recommended for initial test)
```powershell
npx -y @microsoft/m365agentsplayground start --app-endpoint https://azweb53i66j2neilcy.azurewebsites.net/api/messages
```

**Option B**: Teams Sideload
1. Open Teams → Apps → Upload a custom app
2. Upload `appManifest/manifest.json` (or the ZIP package)
3. Open bot chat

### 6.4 Functional Tests

| # | Test | Input | Expected Output | Pass |
|---|------|-------|-----------------|------|
| 1 | Welcome | Open chat | Welcome message with instructions | ☐ |
| 2 | Greeting | `hello` | Conversational response (AI mode) | ☐ |
| 3 | List files | `/list` | List of .prism files in testing/ | ☐ |
| 4 | Help | `/help` | Command reference | ☐ |
| 5 | Parse file | NL: "Parse the GVHD file" | Parsed summary (tool mode) | ☐ |
| 6 | List tables | NL: "Show me the tables" | Table listing | ☐ |
| 7 | Show table | NL: "Show the body weight table" | Table preview (first 10 rows) | ☐ |
| 8 | Plot | `/plot <filename>` | Inline plot image | ☐ |
| 9 | Export | `/export <filename>` | Adaptive Card → signed CSV download | ☐ |
| 10 | AI conversation | "What can you do?" | Conversational summary | ☐ |

---

## 7. Post-Deployment Hardening

### 7.1 Configure Health Check Probe ✅ DONE (May 4, 2026)

```powershell
az resource update --resource-group rg-prism-parser-bot --name azweb53i66j2neilcy \
  --resource-type "Microsoft.Web/sites" --set properties.healthCheckPath="/health"
```

> **Implementation Note**: The `/health` endpoint required a code change in `start_server.py` to bypass JWT middleware. Without this, the health probe returns 401 and App Service marks the container as unhealthy. See [Section 9 — Known Issues](#9-known-issues--mitigations) for the `selective_jwt_middleware` pattern used.

### 7.2 Enable Always On ✅ DONE (May 4, 2026)

```powershell
az webapp config set -g rg-prism-parser-bot -n azweb53i66j2neilcy --always-on true
```

> Note: "Always On" is available on Basic tier and above (we're on Basic B1 ✅).

### 7.3 Wire Application Insights (if not already done)

```powershell
# Get the connection string
$aiConnStr = az monitor app-insights component show -g rg-prism-parser-bot -a azai53i66j2neilcy --query "connectionString" -o tsv

# Set in App Settings
az webapp config appsettings set -g rg-prism-parser-bot -n azweb53i66j2neilcy --settings "APPLICATIONINSIGHTS_CONNECTION_STRING=$aiConnStr"
```

### 7.4 Set Up Azure Monitor Alerts (Recommended)

```powershell
# Alert on HTTP 5xx errors (> 5 in 5 minutes)
az monitor metrics alert create `
  --name "PrismBot-5xx-Alert" `
  --resource-group rg-prism-parser-bot `
  --scopes "/subscriptions/4753cdbc-85bf-4597-918d-8ac3a02dfdf2/resourceGroups/rg-prism-parser-bot/providers/Microsoft.Web/sites/azweb53i66j2neilcy" `
  --condition "total Http5xx > 5" `
  --window-size 5m `
  --evaluation-frequency 1m `
  --description "Alert when 5xx errors exceed threshold"
```

### 7.5 Configure CORS (if needed for webchat)

```powershell
az webapp cors add -g rg-prism-parser-bot -n azweb53i66j2neilcy --allowed-origins "https://teams.microsoft.com" "https://dev.botframework.com"
```

---

## 8. Production Readiness Checklist

### Security
- [x] All secrets in App Settings (not in code)
- [x] JWT middleware validates Bot Framework tokens
- [x] Path traversal prevention on `/plots` endpoint
- [x] File upload validation for ZIP-based `.prism` archives
- [x] File upload size limit (50MB)
- [ ] Client secret not expired — **verify in pre-flight step 3.4**
- [ ] Application Insights connection string set — **verify in pre-flight step 3.6**
- [ ] Consider: Managed identity for Azure OpenAI (replaces API key)

### Reliability
- [x] Health check endpoint (`/health`) exists in code
- [x] Health endpoint bypasses JWT via `selective_jwt_middleware` (fixed May 4, 2026)
- [x] App Service health probe configured — `/health` (set May 4, 2026)
- [x] Always On enabled (set May 4, 2026)
- [x] Startup command: `bash startup.sh`
- [x] PYTHONPATH set in startup.sh and App Settings

### Observability
- [ ] Application Insights connected — **wire in post-deployment step 7.3**
- [x] OpenTelemetry instrumented for Azure OpenAI calls
- [x] Python logging module for structured logs
- [x] Log Analytics workspace exists

### Performance
- [x] Basic B1 plan — adequate for initial deployment
- [x] `asyncio.to_thread()` for non-blocking OpenAI calls
- [x] Async file operations

### Cost
- [x] Basic B1 ~$13/month
- [x] Azure OpenAI gpt-x.xx — consumption-based, GlobalStandard 100K TPM
- [x] Application Insights — free tier up to 5GB/month
- [x] Bot Service F0 — free

---

## 9. Known Issues & Mitigations

| Issue | Impact | Mitigation |
|-------|--------|------------|
| **CRLF in startup.sh** ⚡ | `bash: startup.sh: No such file or directory` — Linux cannot parse `\r\n` line endings | **FIXED**: `build_zip.py` now auto-converts all `.sh` files to LF. **NEVER** edit .sh files with a tool that inserts CRLF. |
| **Health endpoint 401** ⚡ | Azure health probes get 401 from JWT middleware → App Service marks container unhealthy | **FIXED**: `selective_jwt_middleware` in `start_server.py` skips auth for `/health` and `/plots/` paths. |
| **CLI timeout on deploy** ⚡ | `az webapp deployment source config-zip` timeout after 600s with `ServiceUnavailable` | **NOT a failure.** Build continues server-side. Monitor via SCM API (`/api/deployments/latest`). Or use `az webapp deploy --async true`. |
| **503 during build** | Container returns 503 while Oryx build is still running (~10-18 min total) | Wait for build to complete. The container auto-retries startup. Check SCM deployment status. |
| **Concurrent deploy block** | `az webapp deploy` fails with "Another deployment is in progress" | Wait for current build to finish. Check `/api/deployments/latest` for `complete: true`. |
| **ContainerTimeout 230s** | Container fails startup probe on first attempt after fresh build | Normal — zstd extraction + pip install takes time. Platform auto-retries, 2nd attempt succeeds. |
| **MemoryStorage (in-memory)** | Conversation state lost on every restart/deploy | Accept for now; future: Azure Cosmos DB or Blob storage |
| **Python 3.11 vs 3.13** | Minor syntax differences | Code verified compatible with 3.11; no 3.12+ features used |
| **No persistent file storage** | Uploaded .prism files lost on restart | Files stored in local filesystem; future: Azure Blob Storage |
| **No CI/CD pipeline** | Manual zip deploy | Future: GitHub Actions workflow |
| **OpenTelemetry OTLP** | OTLP endpoint defaults to localhost (no collector on Azure) | Silently drops spans; replace with Azure Monitor Exporter |
| **PowerShell Compress-Archive** | Backslash paths break Linux deployments | **ALWAYS** use `build_zip.py` (uses Python `zipfile`) |
| **`cryptography` package** | Missing = PyJWT RS256 crash at JWT validation | Already in requirements.txt |
| **`anonymous_allowed=True`** | Does NOT work on Azure (Bot Framework always sends auth header) | Already using `MsalConnectionManager` pattern |
| **CloudAdapter without connection_manager** | NoneType crash on outbound replies | Already passing `connection_manager=mgr` |
| **Teams message limit** | ~28KB max; large tables truncated | `_cols_preview` truncates wide DataFrames |
| **Analysis types** | Show "unknown" for some .prism files | Cosmetic — analysis results still extracted |
| **gpt-5.4 `max_tokens` unsupported** | HTTP 400 if `max_tokens` is passed | Use `max_completion_tokens` instead, or omit (production code already correct) |
| **gpt-5.4-pro unavailable** | `DeploymentModelNotSupported` in East US 2 | Use gpt-5.4 (available); deploy gpt-5.4-pro in another region if needed |

> ⚡ = Bugs discovered during the May 4, 2026 deployment session

---

## 10. Rollback Procedure

### If deployment fails (build error):
The previous version remains active. Fix the build issue and redeploy.

### If deployment succeeds but app is broken:

**Option A**: Redeploy the last known-good ZIP
```powershell
# If you have the previous deploy.zip:
az webapp deployment source config-zip `
  --resource-group rg-prism-parser-bot `
  --name azweb53i66j2neilcy `
  --src path/to/previous-deploy.zip
```

**Option B**: Restart the App Service
```powershell
az webapp restart -g rg-prism-parser-bot -n azweb53i66j2neilcy
```

**Option C**: Stop the App Service (emergency)
```powershell
az webapp stop -g rg-prism-parser-bot -n azweb53i66j2neilcy
```

### Future improvement
Set up deployment slots for zero-downtime deployments:
- Deploy to staging slot
- Verify staging works
- Swap staging → production

---

## 11. Future Improvements

### Priority 1 (Recommended)
- [ ] **Wire Application Insights** — connect APPLICATIONINSIGHTS_CONNECTION_STRING
- [x] **Configure health probe** — App Service monitors /health endpoint ✅ (May 4, 2026)
- [x] **Enable Always On** — prevent cold starts ✅ (May 4, 2026)

### Priority 2 (Production hardening)
- [ ] **Managed identity for Azure OpenAI** — replace API key with RBAC (Cognitive Services OpenAI User role)
- [ ] **Azure Blob Storage** — persistent file storage for uploaded .prism files
- [ ] **Azure Cosmos DB** — persistent conversation state (replace MemoryStorage)
- [ ] **Set up 5xx/response-time alerts** — proactive monitoring

### Priority 3 (Automation & scaling)
- [ ] **GitHub Actions CI/CD** — auto-deploy on push to main branch
- [ ] **Deployment slots** — staging slot for zero-downtime deploys
- [ ] **Scale up** — Standard S1 or Premium for autoscaling when needed
- [ ] **Custom domain + SSL** — professional URL instead of azurewebsites.net

### Priority 4 (Nice to have)
- [ ] **IaC (Bicep)** — codify all resource provisioning for reproducibility
- [ ] **Azure Key Vault** — store secrets (client secret, OpenAI API key) in Key Vault with managed identity access
- [ ] **OpenTelemetry → Azure Monitor** — replace OTLP exporter with `azure-monitor-opentelemetry-exporter`
- [ ] **Rate limiting** — protect against abuse
- [ ] **IP restrictions** — lock down to Bot Framework IPs only

---

## 12. Architecture Overview

```
User (Teams / Webchat)
    │
    ▼
Azure Bot Service (PrismParserBot)
    │  Bot Framework protocol
    ▼
Azure App Service (azweb53i66j2neilcy)
    │  POST /api/messages
    ▼
aiohttp server (start_server.py)
    │  selective_jwt_middleware
    │  ├─ /health, /plots/* → SKIP JWT (200 OK)
    │  └─ /api/messages     → ENFORCE JWT
    ▼
AgentApplication (app.py)
    │  on_message handler
    ▼
AI Agent (ai_agent.py)                     ◄── Azure OpenAI gpt-5.4
    │  function calling                         (ms365sdk-resource)
    │  OpenTelemetry tracing
    ▼
20 Tool Functions (app.py)
    │  parse, list, show, export, plot, merge...
    ▼
prism_extractor library
    │  PrismParser → PrismDoc → PrismPlotter
    ▼
GraphPad Prism .prism files (ZIP/XML)
```

---

## 13. Troubleshooting

### Deployment appears to fail (CLI timeout)
This is the **most common false alarm**. `az webapp deployment source config-zip` has a default timeout (~600s). If the build takes longer (ours takes ~833s), the CLI returns `ServiceUnavailable`, but the **build is still running**.

**How to confirm**: Check the SCM deployment API:
```powershell
# Get Kudu credentials
$creds = az webapp deployment list-publishing-credentials -g rg-prism-parser-bot -n azweb53i66j2neilcy -o json | ConvertFrom-Json

# Check deployment status
$auth = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("$($creds.publishingUserName):$($creds.publishingPassword)"))
Invoke-RestMethod -Uri "https://azweb53i66j2neilcy.scm.azurewebsites.net/api/deployments/latest" -Headers @{Authorization="Basic $auth"} | Select-Object status, complete, active, status_text
```

Status `4` + `complete=True` = success. Status `1` = still building. Wait and re-check.

### 503 after deployment
The container returns 503 during and shortly after the Oryx build. This is **expected behavior**, not a code bug.

**Timeline**: ZIP upload → build (~14 min) → container restart → zstd extraction (~44s) → startup (~5s) → warmup probe (~121s) → **Site started**

**How to verify it will resolve itself**:
1. Check SCM deployment status (see above) — if `status=4, complete=true`, the build succeeded
2. Wait 3-5 more minutes for container startup + warmup probe
3. Check docker logs: `az webapp log download -g rg-prism-parser-bot -n azweb53i66j2neilcy --log-file logs.zip`
4. Look for `Site started.` in `LogFiles/*docker.log`

### `bash: startup.sh: No such file or directory`
**Two possible causes**:
1. **Build not finished**: The container restarted before the build completed. The startup.sh file doesn't exist yet because the build artifacts haven't been deployed. Wait for the build to finish.
2. **CRLF line endings**: The .sh file has Windows `\r\n` endings. Linux interprets `startup.sh\r` as the filename. **Fix**: Ensure `build_zip.py` converts .sh files to LF (already fixed as of May 4, 2026).

### Health endpoint returns 401
The default JWT middleware protects ALL routes, including `/health`. Azure health probes don't carry Bot Framework JWT tokens.

**Fix**: `start_server.py` uses `selective_jwt_middleware` that skips auth for `/health` and `/plots/` paths:
```python
_SKIP_AUTH_PATHS = {"/health", "/plots"}

@middleware
async def selective_jwt_middleware(request, handler):
    path = request.path
    if path in _SKIP_AUTH_PATHS or path.startswith("/plots/"):
        return await handler(request)
    return await jwt_authorization_middleware(request, handler)
```

### Bot doesn't respond in webchat
1. Check App Service is running: `az webapp show -g rg-prism-parser-bot -n azweb53i66j2neilcy --query "state"`
2. Download logs: `az webapp log download -g rg-prism-parser-bot -n azweb53i66j2neilcy --log-file logs.zip`
3. Look for errors in `LogFiles/*default_docker.log`

### JWT/Auth errors
1. Verify all `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__*` env vars are set correctly
2. Ensure bot endpoint matches: `az bot show -g rg-prism-parser-bot -n PrismParserBot --query "properties.endpoint"`
3. Check that `microsoft-agents-authentication-msal` is in requirements.txt

### AI agent not responding (slash commands work)
1. Verify Azure OpenAI env vars are set (`AZURE_OPENAI_*`)
2. Check that `openai>=1.30.0` is in requirements.txt
3. The AI agent fails gracefully — if unavailable, the legacy slash-command router handles requests

### 502 Bad Gateway
1. Usually means the Python process crashed during startup
2. Check `*default_docker.log` for the specific error
3. Common causes: missing dependency, import error, missing env var

### Deployment fails
1. Ensure `SCM_DO_BUILD_DURING_DEPLOYMENT=true` is set
2. Check that the ZIP was built with Python (forward slashes), not PowerShell
3. Verify all dependencies in requirements.txt have valid version constraints

### "Another deployment is in progress"
When using `az webapp deploy --async true`, if a previous build is still running, you'll get this error. Wait for the current build to complete (check `/api/deployments/latest` for `complete: true`) before starting a new deployment.

---

## 14. Local Development

### Running locally
```powershell
cd prism_parser-main
.\.venv\Scripts\Activate.ps1
python app.py --local    # Starts on port 3978 (skips JWT auth)
```

In a separate terminal:
```powershell
npx -y @microsoft/m365agentsplayground start --app-endpoint http://localhost:3978/api/messages
```

### Dev Tunnel (for Teams testing)
```powershell
.\devTools\Start-TeamsDev.ps1
.\devTools\Update-BotEndpoint.ps1 -Endpoint "https://kcskc6n8-3978.use.devtunnels.ms/api/messages"

# When done, restore production endpoint
.\devTools\Update-BotEndpoint.ps1 -Endpoint "https://azweb53i66j2neilcy.azurewebsites.net/api/messages"
.\devTools\Stop-TeamsDev.ps1
```

> **IMPORTANT**: Always restore the production endpoint after local testing!

---

## 15. Related Documentation

For additional reference material not covered in this deployment plan, see [docs/DEPLOY_README.md](docs/DEPLOY_README.md):

- **Bugs Fixed & Root Cause Analysis** — 5 bugs with detailed RCA from the initial deployment (the most valuable debugging reference)
- **SDK Authentication Pattern** — the only working M365 Agents SDK (Python v0.8.0) auth configuration, reverse-engineered from SDK source
- **Lessons Learned** — 10 hard-won operational lessons (PowerShell ZIP paths, cryptography dependency, SDK patterns, etc.)
- **Key Files Reference** — file table with line counts and purposes
- **Complete Tool Functions List** — all 20 tool functions
- **Timeline of Deployment Fixes** — chronological bug-fix history

---

## 16. May 4, 2026 Deployment Session — End-to-End Walkthrough

This section documents the complete deployment experience for future reference. Three deployment attempts were made; two critical bugs were discovered and fixed.

### Deploy 1 — CRLF Bug (FAILED)

**Steps taken**:
1. Pre-flight checklist passed (all 9 checks OK)
2. Built deploy.zip (`python devTools/build_zip.py`) → 5,558,123 bytes, 40 files
3. Deployed: `az webapp deployment source config-zip` → returned `complete: true`
4. Container restarted, but logs showed:

```
bash: startup.sh: No such file or directory
```

**Root Cause**: `startup.sh` had Windows CRLF (`\r\n`) line endings. Linux bash interpreted the filename as `startup.sh\r` — file not found.

**Fix**: Updated `devTools/build_zip.py` to auto-convert all `.sh` files to LF during zip creation:
```python
if ext == '.sh':
    with open(filepath, 'rb') as fh:
        content = fh.read().replace(b'\r\n', b'\n')
    zf.writestr(arcname, content)
    continue
```

### Deploy 2 — Success (but missing health hardening)

**Steps taken**:
1. Rebuilt deploy.zip with CRLF fix
2. Deployed: `az webapp deployment source config-zip` → returned `complete: true`
3. Docker logs confirmed: `Site started.` at container startup
4. Verified: `/health` returned 200, `/api/messages` returned 401 (JWT correctly enforced)
5. Bot working end-to-end

**Missing**: Health endpoint was not protected against future JWT middleware changes, and Always On / health probe were not configured.

### Deploy 3 — Health Hardening + Selective JWT Middleware

**Steps taken**:
1. Added `selective_jwt_middleware` to `start_server.py`:
   - `_SKIP_AUTH_PATHS = {"/health", "/plots"}` — bypasses JWT for health probes and plot serving
   - All other routes (including `/api/messages`) still enforce JWT
2. Enabled Always On: `az webapp config set --always-on true`
3. Set health check path: `az resource update --set properties.healthCheckPath="/health"`
4. Deployed: `az webapp deployment source config-zip` → **CLI timed out** (ServiceUnavailable)
5. Checked SCM API — build was still running (status=1)
6. Waited ~15 minutes — build completed (status=4, complete=true)
7. Container restarted, showed `bash: startup.sh: No such file or directory` briefly (build not fully deployed yet)
8. After 2nd container restart: `Site started.` confirmed, warmup probe succeeded in 121s

**Final verification**:
- `GET /health` → 200 OK (no JWT required)
- `GET /api/messages` → 401 (JWT enforced)
- `POST /api/messages` → 401 (JWT enforced)
- Docker log: `Site started.`

### Key Learnings

1. **Always convert .sh files to LF** — Windows editors insert CRLF by default. The `build_zip.py` now handles this automatically.
2. **CLI timeout ≠ deployment failure** — the build continues server-side. Always check the SCM deployment API.
3. **Oryx builds take ~14 minutes** — don't panic when the CLI times out. Full pipeline (build + deploy + startup) is ~18 minutes.
4. **Container may restart 2-3 times** during build — this is normal. The platform tries to start the container even before the build is done.
5. **Health endpoints must bypass JWT** — or Azure health probes will mark the container as unhealthy.
6. **The `/plots/` endpoint also needs JWT bypass** — inline plot images are served to Teams via direct URL, not through the Bot Framework message channel.

---

## Quick Reference

### One-Liner Deploy
```powershell
cd "C:\Users\Jacques Nakkash\Documents\python\prism_parser_JN\prism_parser-main"; .\.venv\Scripts\Activate.ps1; python devTools/build_zip.py; az webapp deployment source config-zip --resource-group rg-prism-parser-bot --name azweb53i66j2neilcy --src devTools/build/deploy.zip
```

### Key URLs
| Resource | URL |
|----------|-----|
| App Service | https://azweb53i66j2neilcy.azurewebsites.net |
| Health Endpoint | https://azweb53i66j2neilcy.azurewebsites.net/health |
| Bot Endpoint | https://azweb53i66j2neilcy.azurewebsites.net/api/messages |
| Azure Portal | https://portal.azure.com/#@/resource/subscriptions/4753cdbc-85bf-4597-918d-8ac3a02dfdf2/resourceGroups/rg-prism-parser-bot |
| App Service Logs | https://portal.azure.com/#@/resource/subscriptions/4753cdbc-85bf-4597-918d-8ac3a02dfdf2/resourceGroups/rg-prism-parser-bot/providers/Microsoft.Web/sites/azweb53i66j2neilcy/logStream |

### Environment Variables (App Settings)
```
SCM_DO_BUILD_DURING_DEPLOYMENT=true
PORT=8000
PYTHONPATH=/home/site/wwwroot
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID=c357e3c1-0430-4d7a-83ee-e96f917ec2bf
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET=(secret)
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID=c30c9ce1-2564-4ea1-b811-b879d0c85ca4
AZURE_OPENAI_ENDPOINT=https://ms365sdk-resource.openai.azure.com/
AZURE_OPENAI_API_KEY=(key)
AZURE_OPENAI_DEPLOYMENT_NAME=gpt-5.4
AZURE_OPENAI_API_VERSION=2025-04-01-preview
APPLICATIONINSIGHTS_CONNECTION_STRING=(connection string)
```
