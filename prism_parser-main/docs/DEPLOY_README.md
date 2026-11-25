<!-- Note 1: This deployment guide doubles as a post-mortem — it documents not
     just HOW to deploy, but the 5 bugs encountered during the first deployment
     and their root causes.  This pattern ("deployment guide + war stories") is
     valuable because Azure Bot Framework deployments involve multiple interacting
     systems (App Service, Bot Service, Entra ID, JWT validation) and errors at
     any layer can be cryptic.  The root cause analysis in section 7 is the most
     valuable part of this document for future debugging.  -->

# Prism Parser Bot — Azure Deployment Guide

> **Status**: FULLY WORKING on Azure as of March 22, 2026  
> **Model**: Upgraded to **gpt-5.4** (gpt-5.4-2026-03-05) — verified July 2026  
> **Verified via**: Playwright MCP browser automation + M365 Agents Playground — welcome message, conversational responses, and AI tool-calling pipeline all functional  
> **Branch**: `v4`

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Azure Resources](#azure-resources)
3. [Prerequisites](#prerequisites)
4. [Environment Variables (Azure App Settings)](#environment-variables-azure-app-settings)
5. [How to Deploy](#how-to-deploy)
6. [How to Verify](#how-to-verify)
7. [Bugs Fixed & Root Cause Analysis](#bugs-fixed--root-cause-analysis)
8. [SDK Authentication Pattern](#sdk-authentication-pattern)
9. [Key Files Reference](#key-files-reference)
10. [Local Development](#local-development)
11. [Lessons Learned](#lessons-learned)
12. [Troubleshooting](#troubleshooting)

---

## Architecture Overview

<!-- Note 2: The architecture below shows a 7-layer request pipeline.  Each
     layer adds a specific responsibility:
     - Azure Bot Service: protocol routing + channel abstraction (Teams, webchat, etc.)
     - aiohttp: HTTP server + JWT middleware (validates Bot Framework tokens)
     - AgentApplication: SDK turn management (conversation state, turn context)
     - AI Agent: NLP-to-tool mapping (function calling via OpenAI API)
     - Tool Functions: thin dispatchers that call prism_extractor methods
     - prism_extractor: pure parsing library (no bot/SDK dependencies)
     This layering follows the "Ports and Adapters" (hexagonal) architecture
     pattern — the core library has no knowledge of the bot framework.  -->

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
    │  JWT authorization middleware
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

The bot is a **Microsoft 365 Agents SDK** application that:
1. Receives messages via the Bot Framework protocol (Azure Bot Service → App Service)
2. Routes through an **Azure OpenAI gpt-5.4 function-calling agent** (with OpenTelemetry tracing) that decides whether to call a tool or respond conversationally
3. Executes one of **20 tool functions** that use the `prism_extractor` library to parse, analyze, plot, and export GraphPad Prism files
4. Falls back to a legacy slash-command router if the AI agent is unavailable
5. Supports **Teams file uploads** — users can drag-and-drop .prism files into chat
6. Delivers export files via **Adaptive Cards with expiring signed download links**
7. Serves **inline plot images** via Adaptive Cards with `/plots/{filename}` endpoint

---

## Azure Resources

| Resource | Name | Details |
|----------|------|---------|
| **Resource Group** | `rg-prism-parser-bot` | Contains all resources |
| **App Service** | `azweb53i66j2neilcy` | East US, Python 3.11, Linux, Always On, B1 plan |
| **App Service Plan** | `azasp53i66j2neilcy` | Basic tier |
| **Bot Service** | `PrismParserBot` | Bot Framework registration |
| **App Registration** | `c357e3c1-0430-4d7a-83ee-e96f917ec2bf` | SingleTenant |
| **Tenant ID** | `c30c9ce1-2564-4ea1-b811-b879d0c85ca4` | Azure AD tenant |
| **Azure OpenAI** | `ms365sdk-resource` | East US 2, gpt-5.4 deployment (+ gpt-4o, gpt-5-chat-1 fallbacks) |
| **Messaging Endpoint** | `https://azweb53i66j2neilcy.azurewebsites.net/api/messages` | Production |

---

## Prerequisites

- **Azure CLI** (`az`) installed and logged in
- **Python 3.11+** (for build script)
- **Azure subscription** with the above resources provisioned
- **App Registration** with client secret (SingleTenant)
- **Azure OpenAI** resource with gpt-5.4 deployment (gpt-4o available as fallback)

---

## Environment Variables (Azure App Settings)

These MUST be set in Azure App Service → Configuration → Application Settings:

### Required for SDK / Bot Framework Auth
```
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID=c357e3c1-0430-4d7a-83ee-e96f917ec2bf
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET=<your-client-secret>
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID=c30c9ce1-2564-4ea1-b811-b879d0c85ca4
```

> **Why this naming convention?** The `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__*` pattern is required by the Microsoft 365 Agents SDK's `load_configuration_from_env()` function. The double-underscore (`__`) is the standard separator for hierarchical configuration keys. It parses into the nested dict structure:
> ```json
> { "CONNECTIONS": { "SERVICE_CONNECTION": { "SETTINGS": { "CLIENTID": "...", "CLIENTSECRET": "...", "TENANTID": "..." } } } }
> ```

### Required for Azure OpenAI
```
AZURE_OPENAI_ENDPOINT=https://ms365sdk-resource.openai.azure.com/
AZURE_OPENAI_API_KEY=<your-api-key>
AZURE_OPENAI_DEPLOYMENT_NAME=gpt-5.4
AZURE_OPENAI_API_VERSION=2025-04-01-preview
```

> ⚠️ **gpt-5.4 note**: This model does NOT support the `max_tokens` parameter. Use `max_completion_tokens` instead, or omit it entirely. The production `ai_agent.py` does not set either, so no issue there.

### Required for Azure App Service
```
SCM_DO_BUILD_DURING_DEPLOYMENT=true
PORT=8000
PYTHONPATH=/home/site/wwwroot
```

### Optional — OpenTelemetry Tracing
```
OTLP_ENDPOINT=http://localhost:4319
OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true
```
> These are set automatically in `ai_agent.py`. Override `OTLP_ENDPOINT` in App Settings to send traces to a remote collector (e.g., Azure Monitor, Jaeger).

### Optional — Bot Endpoint (for inline plot images)
```
BOT_ENDPOINT=https://azweb53i66j2neilcy.azurewebsites.net
```
> Required for serving plot images in Teams Adaptive Cards. Defaults to `http://localhost:<PORT>` if unset.

### How to set them via CLI
```bash
az webapp config appsettings set \
  --resource-group rg-prism-parser-bot \
  --name azweb53i66j2neilcy \
  --settings \
    SCM_DO_BUILD_DURING_DEPLOYMENT=true \
    PORT=8000 \
    PYTHONPATH=/home/site/wwwroot \
    CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID=c357e3c1-0430-4d7a-83ee-e96f917ec2bf \
    CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET=<secret> \
    CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID=c30c9ce1-2564-4ea1-b811-b879d0c85ca4 \
    AZURE_OPENAI_ENDPOINT=https://ms365sdk-resource.openai.azure.com/ \
    AZURE_OPENAI_API_KEY=<key> \
    AZURE_OPENAI_DEPLOYMENT_NAME=gpt-5.4 \
    AZURE_OPENAI_API_VERSION=2025-04-01-preview
```

---

## How to Deploy

### Step 1: Build the deployment ZIP

<!-- Note 3: The build_zip.py script is critical infrastructure.  It uses Python's
     zipfile module instead of OS-level tools because: (1) it guarantees forward-slash
     paths needed by Linux, (2) it applies fine-grained inclusion/exclusion rules,
     and (3) it's cross-platform (works on Windows dev machines deploying to Linux).
     The exclusion list keeps the ZIP small (~305KB) by removing dev tools, test files,
     docs, and caches — only production code ships.  -->

```powershell
cd prism_parser-main
python devTools/build_zip.py
```

This creates `devTools/build/deploy.zip` from the runtime allowlist.

**What `build_zip.py` does:**
- Uses Python's `zipfile` module (NOT PowerShell's `Compress-Archive` — see [Lessons Learned](#lessons-learned))
- Excludes directories: `venv`, `.venv`, `__pycache__`, `.git`, `.github`, `devTools`, `testing`, `analysis_output`, `prism_parser.egg-info`, `.vscode`, `docs`, `memories`, `.claude`, `node_modules`, `.copilot-tracking`, `.playwright-mcp`
- Excludes files: `.env`, `dmypy`, `.gitignore`, `.gitattributes`, `PrismParserBot.zip`
- Includes the bot runtime files and Python SDK source; the Teams manifest and icons use a separate package.
- Excludes local `.prism` fixtures, runtime uploads, generated outputs and logs. For signing and storage settings, see the [operations guide](../memories/repo/operations.md).
- All paths use **forward slashes** (critical for Linux deployment)

### Step 2: Deploy to Azure

```powershell
az webapp deployment source config-zip `
  --resource-group rg-prism-parser-bot `
  --name azweb53i66j2neilcy `
  --src devTools/build/deploy.zip
```

### Step 3: Wait for deployment

The Oryx build system will:
1. Detect `requirements.txt` in the zip root
2. Create a virtual environment named `antenv`
3. Install all dependencies using `uv pip install` (fast)
4. Start the site

Total time: **~3-5 minutes** (build ~2-3 min + startup ~1-2 min)

### Step 4: Verify

Check deployment status:
```bash
az webapp show --name azweb53i66j2neilcy --resource-group rg-prism-parser-bot --query "state" -o tsv
# Should return: Running
```

Check logs:
```bash
az webapp log download --name azweb53i66j2neilcy --resource-group rg-prism-parser-bot --log-file logs.zip
```

---

## How to Verify

### Option A: Azure Portal Webchat
1. Go to Azure Portal → Bot Services → PrismParserBot
2. Click "Test in Web Chat" (under Settings)
3. Wait for the welcome message to appear
4. Type "hello" — should get a conversational response
5. Type "what tables are in the GVHD file?" — should get 4 tables listed

### Option B: Direct Line Webchat URL
Get the Direct Line secret:
```bash
az bot directline show --name PrismParserBot --resource-group rg-prism-parser-bot --with-secrets true
```

Use the secret in the webchat embed URL for testing.

### Option C: Playwright MCP (Automated)
Navigate to the webchat URL using Playwright, type messages, and verify responses. This is how the final verification was done — see [Test Results](#test-results).

### Test Results (March 22, 2026 — ALL PASS)

| Test | Input | Expected | Result |
|------|-------|----------|--------|
| Welcome message | (auto on connect) | Help text with all commands | ✅ PASS |
| Greeting | "hello" | Conversational response | ✅ PASS |
| Data query | "what tables are in the GVHD file?" | 4 tables with dimensions | ✅ PASS |
| Console errors | N/A | Zero errors | ✅ PASS |

---

## Bugs Fixed & Root Cause Analysis

<!-- Note 4: These 5 bugs are a masterclass in Azure bot deployment debugging.
     They illustrate a common pattern: each fix reveals the NEXT bug in the
     pipeline.  Bug #1 (missing cryptography) prevented JWT validation from
     even starting.  Once fixed, Bug #3 (invalid audience) surfaced because
     now JWT validation RUNS but fails on audience check.  Once fixed, Bug #4
     (no connection manager) surfaced because now inbound auth works but
     outbound token acquisition fails.  This "peeling the onion" debugging
     pattern is typical when deploying multi-layer systems for the first time.  -->

### Bug #1: MissingCryptographyError

**Error:**
```
jwt.exceptions.MissingCryptographyError: RS256 requires 'cryptography' to be installed.
```

**Root Cause:** PyJWT uses RS256 for Bot Framework JWT token validation. `cryptography` is an optional dependency of PyJWT that's required for RS256 but isn't automatically installed.

**Fix:** Added `cryptography>=42.0.0` to `requirements.txt`.

**Verification:** After deployment, `cryptography==46.0.5` was installed by Oryx.

---

### Bug #2: Missing startup.sh

**Error:** Azure App Service couldn't find the startup script.

**Root Cause:** The App Service was configured with `Startup Command: bash startup.sh` but the file didn't exist in the deployment package.

**Fix:** Created `startup.sh`:
```bash
#!/bin/bash
export PYTHONPATH="/home/site/wwwroot"
python app.py
```

**Key Detail:** `PYTHONPATH` must be set to `/home/site/wwwroot` so Python can find the `prism_extractor` package and other local modules.

---

### Bug #3: Invalid Audience JWT Error

**Error:**
```
Invalid audience: c357e3c1-0430-4d7a-83ee-e96f917ec2bf
```
(In `jwt_token_validator.py` line 32)

**Root Cause:** The original code used:
```python
# BROKEN — CLIENT_ID is never set, audience validation always fails
AgentAuthConfiguration(anonymous_allowed=True)
```

The SDK's `_jwt_patch_is_valid_aud()` method iterates the `_connections` dict, but since `anonymous_allowed=True` was set without providing connection details, `CLIENT_ID` was `None`, so the method always returned `False`.

**Critical Insight:** `anonymous_allowed=True` ONLY skips authentication when there is NO `Authorization` header in the request. The Azure Bot Framework **ALWAYS** sends an Authorization header, so `anonymous_allowed` has no effect in production — the JWT is always validated and the audience check always runs.

**Fix:** Replaced with the SDK's official pattern:
```python
_CONNECTION_MANAGER = MsalConnectionManager(**_SDK_CONFIG)
auth_config = _CONNECTION_MANAGER.get_default_connection_configuration()
```

This creates an `AgentAuthConfiguration` with the correct `CLIENT_ID` from the environment variables, so audience validation passes.

**SDK Source Analyzed:**
- `jwt_token_validator.py` — calls `self.configuration._jwt_patch_is_valid_aud(decoded_token["aud"])`
- `agent_auth_configuration.py` — `_jwt_patch_is_valid_aud()` checks CLIENT_ID against audience
- `jwt_authorization_middleware.py` — when Authorization header exists, always validates

---

### Bug #4: NoneType Connection Manager

**Error:**
```
AttributeError: 'NoneType' object has no attribute 'get_token_provider'
```
(In `rest_channel_service_client_factory.py` line 161)

**Root Cause:** The original code created the adapter without a connection manager:
```python
# BROKEN — no connection_manager means no outbound token acquisition
_ADAPTER = CloudAdapter()
```

When the bot tried to send a reply, the SDK's `channel_service_adapter.py` called `self._channel_service_client_factory.create_user_token_client()` which needs a connection manager to acquire outbound tokens via MSAL. Without one, the factory was `None`.

**Fix:**
```python
_CONNECTION_MANAGER = MsalConnectionManager(**_SDK_CONFIG)
_ADAPTER = CloudAdapter(connection_manager=_CONNECTION_MANAGER)
```

Also required adding `microsoft-agents-authentication-msal>=0.8.0` to `requirements.txt`.

---

### Bug #5: Missing Azure OpenAI Environment Variables

**Error:** AI agent returned "unavailable" — fell back to slash-command router.

**Root Cause:** The 4 Azure OpenAI environment variables were not set in App Service settings.

**Fix:**
```bash
az webapp config appsettings set --resource-group rg-prism-parser-bot --name azweb53i66j2neilcy --settings \
  AZURE_OPENAI_ENDPOINT=https://ms365sdk-resource.openai.azure.com/ \
  AZURE_OPENAI_API_KEY=<key> \
  AZURE_OPENAI_DEPLOYMENT_NAME=gpt-5.4 \
  AZURE_OPENAI_API_VERSION=2025-04-01-preview
```

---

## SDK Authentication Pattern

<!-- Note 5: This section is the most reusable part of this document.  The
     M365 Agents SDK (Python v0.8.0) has sparse documentation, and the correct
     auth pattern was reverse-engineered from SDK source code and test samples.
     The 6-step initialization sequence below is the ONLY working configuration
     — deviating from any step produces the bugs documented in section 7.
     If you're building a new bot with this SDK, copy this pattern verbatim.  -->

The following pattern is the **correct, working configuration** for the Microsoft 365 Agents SDK (Python v0.8.0). It was derived from the official SDK samples at `microsoft/Agents-for-python` on GitHub (`test_samples/app_style/emtpy_agent.py`).

```python
import os
from microsoft_agents.hosting.core import AgentApplication, TurnState, MemoryStorage
from microsoft_agents.hosting.aiohttp import CloudAdapter
from microsoft_agents.activity import load_configuration_from_env
from microsoft_agents.authentication.msal import MsalConnectionManager
from start_server import start_server

# 1. Parse CONNECTIONS__SERVICE_CONNECTION__SETTINGS__* env vars into nested dict
_SDK_CONFIG = load_configuration_from_env(os.environ)

# 2. Create MSAL connection manager for token acquisition (inbound + outbound)
_CONNECTION_MANAGER = MsalConnectionManager(**_SDK_CONFIG)

# 3. Create CloudAdapter WITH connection_manager (required for outbound replies)
_ADAPTER = CloudAdapter(connection_manager=_CONNECTION_MANAGER)

# 4. Create the AgentApplication
AGENT_APP = AgentApplication[TurnState](
    storage=MemoryStorage(),
    adapter=_ADAPTER,
    **_SDK_CONFIG
)

# 5. Get auth configuration (provides CLIENT_ID for JWT audience validation)
auth_config = _CONNECTION_MANAGER.get_default_connection_configuration()

# 6. Start the server
start_server(AGENT_APP, auth_config)
```

### What each step does:

| Step | Function | Purpose |
|------|----------|---------|
| 1 | `load_configuration_from_env(os.environ)` | Parses `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID` etc. into `{"CONNECTIONS": {"SERVICE_CONNECTION": {"SETTINGS": {"CLIENTID": "..."}}}}` |
| 2 | `MsalConnectionManager(**config)` | Creates MSAL client for acquiring tokens (both for validating inbound JWTs and acquiring outbound tokens when the bot sends replies) |
| 3 | `CloudAdapter(connection_manager=...)` | Bot Framework protocol adapter — needs connection_manager to send outbound messages |
| 4 | `AgentApplication[TurnState](...)` | Core SDK class — registers handlers, manages turn state |
| 5 | `.get_default_connection_configuration()` | Returns `AgentAuthConfiguration` with correct CLIENT_ID for JWT audience validation |
| 6 | `start_server(app, auth)` | Boots aiohttp with JWT middleware |

### What does NOT work (and why):

```python
# ❌ BROKEN: No CLIENT_ID → audience validation always fails
auth = AgentAuthConfiguration(anonymous_allowed=True)

# ❌ BROKEN: No connection_manager → outbound token acquisition fails
adapter = CloudAdapter()

# ❌ BROKEN: Passing client_id/tenant_id directly (wrong kwarg names)
auth = AgentAuthConfiguration(client_id="...", tenant_id="...")
```

---

## Key Files Reference

| File | Purpose | Lines |
|------|---------|-------|
| `app.py` | Main entry point — SDK wiring, 20 tool functions, on_message handler, Teams file upload/download, file consent cards, inline plot images, legacy fallback | ~1730 |
| `ai_agent.py` | Azure OpenAI function-calling agent — 20 TOOLS schemas, process_message(), SYSTEM_PROMPT, OpenTelemetry tracing | ~520 |
| `config.py` | DefaultConfig class — reads all env vars (PORT, APP_ID, AZURE_OPENAI_*, BOT_ENDPOINT) | ~90 |
| `start_server.py` | aiohttp bootstrap — JWT middleware, /api/messages, /health, /plots/{filename} endpoints | ~160 |
| `startup.sh` | Azure startup script — export PYTHONPATH, run app.py | 7 |
| `requirements.txt` | 20+ dependencies with version constraints (SDK, OpenAI, plotting, tracing) | ~50 |
| `devTools/build_zip.py` | Build script — creates deploy.zip with forward slashes, comprehensive exclusion rules | ~45 |
| `appManifest/manifest.json` | Teams manifest — 10 commands, v1.17 schema, app version 1.1.0 | ~120 |
| `prism_extractor/` | Core parsing library — parser.py, extractors/, models/, plotting/ | ~800+ total |

### requirements.txt (current)
```
# Core
pandas>=1.5.0
pydantic>=2.0.0
tabulate>=0.9.0
python-dotenv>=1.0.0

# Microsoft 365 Agents SDK
microsoft-agents-hosting-aiohttp>=0.8.0
microsoft-agents-authentication-msal>=0.8.0
aiohttp>=3.9.0
cryptography>=42.0.0

# Azure OpenAI
openai>=1.30.0

# Plotting
matplotlib>=3.7.0
seaborn>=0.13.0

# Agent Framework (AI Toolkit debugging)
agent-framework==1.0.0rc3
azure-ai-agentserver-core==1.0.0b16
azure-ai-agentserver-agentframework==1.0.0b16
agent-dev-cli

# OpenTelemetry tracing
opentelemetry-instrumentation-openai-v2==2.1b0
opentelemetry-sdk==1.34.1
opentelemetry-exporter-otlp-proto-http==1.34.1

# Debugging
debugpy
```

> **Note on deployment size**: The plotting and tracing packages significantly increase the deployment build time. If you don't need plotting or tracing in production, consider creating a minimal `requirements-prod.txt`.

---

## Local Development

### Running locally
```powershell
cd prism_parser-main
.\.venv\Scripts\Activate.ps1
python app.py    # Starts on port 3978
```

In a separate terminal:
```powershell
npx -y @microsoft/m365agentsplayground start --app-endpoint http://localhost:3978/api/messages
```

### Local .env file
Create `prism_parser-main/.env`:
```
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID=c357e3c1-0430-4d7a-83ee-e96f917ec2bf
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET=<secret>
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID=c30c9ce1-2564-4ea1-b811-b879d0c85ca4
AZURE_OPENAI_ENDPOINT=https://ms365sdk-resource.openai.azure.com/
AZURE_OPENAI_API_KEY=<key>
AZURE_OPENAI_DEPLOYMENT_NAME=gpt-5.4
AZURE_OPENAI_API_VERSION=2025-04-01-preview
```

### Dev Tunnel (for Teams testing)
```powershell
# Start dev tunnel
.\devTools\Start-TeamsDev.ps1

# Update bot endpoint to dev tunnel
.\devTools\Update-BotEndpoint.ps1 -Endpoint "https://kcskc6n8-3978.use.devtunnels.ms/api/messages"

# When done, restore production endpoint
.\devTools\Update-BotEndpoint.ps1 -Endpoint "https://azweb53i66j2neilcy.azurewebsites.net/api/messages"

# Stop dev tunnel
.\devTools\Stop-TeamsDev.ps1
```

> **IMPORTANT**: Always restore the production endpoint after local testing!

---

## Lessons Learned

<!-- Note 6: These 10 lessons are hard-won operational knowledge specific to the
     Azure App Service + Bot Framework + Python SDK stack.  They're the kind of
     information that doesn't appear in official docs but is essential for a
     successful deployment.  Lesson #1 (PowerShell ZIP paths) is especially
     insidious because the deployment succeeds but the app crashes with
     ImportError — the files exist but in flat names like "prism_extractor\\parser.py"
     instead of a directory hierarchy.  -->

### 1. Never use PowerShell Compress-Archive for Linux deployments
PowerShell's `Compress-Archive` creates ZIP files with backslash (`\`) path separators. Linux App Service expects forward slashes (`/`). This silently breaks the directory structure — files end up with names like `prism_extractor\parser.py` instead of being in a `prism_extractor/` directory.

**Always use Python's `zipfile` module** with `.replace(os.sep, '/')`.

### 2. cryptography is a hidden PyJWT dependency
The `microsoft-agents-hosting-aiohttp` SDK uses PyJWT for RS256 token validation. PyJWT's RS256 support requires `cryptography`, but it's listed as an optional dependency. On Azure (clean environment), it won't be present unless explicitly listed in `requirements.txt`.

### 3. anonymous_allowed=True doesn't help on Azure
The Bot Framework ALWAYS sends an Authorization header. `anonymous_allowed=True` only skips auth when there's NO header. So on Azure, you MUST provide proper CLIENT_ID for audience validation.

### 4. CloudAdapter needs a connection_manager
Without a `connection_manager`, the adapter can't acquire tokens for outbound messages (bot replies). The bot receives messages fine but crashes when trying to respond.

### 5. Use az webapp deployment source config-zip
The `az webapp deployment source config-zip` command is the reliable deployment method. Other variants (`az webapp deploy --type zip`) had issues.

### 6. SCM_DO_BUILD_DURING_DEPLOYMENT is required
Without this setting set to `true`, the Oryx build system won't process `requirements.txt` and install dependencies. The site will fail to start with ImportError.

### 7. startup.sh must set PYTHONPATH
On Azure App Service, the working directory might not be on the Python path. Setting `PYTHONPATH=/home/site/wwwroot` ensures the bot can import local modules like `prism_extractor`.

### 8. Oryx build uses uv
Azure's Oryx build system uses `uv` for fast pip installs. The venv is created as `antenv` (not `venv` or `.venv`). This is automatic — no configuration needed.

### 9. Follow SDK sample patterns exactly
The Microsoft 365 Agents SDK (Python) has specific initialization patterns. The working pattern comes from `microsoft/Agents-for-python` → `test_samples/app_style/emtpy_agent.py`. Deviating from it (e.g., manually constructing auth configs) leads to subtle bugs.

### 10. Read SDK source code when debugging
When SDK errors are cryptic, reading the actual SDK source code on GitHub (`microsoft/Agents-for-python`) is essential. Key files for auth debugging:
- `jwt_token_validator.py` — token validation logic
- `agent_auth_configuration.py` — auth config and audience checking
- `jwt_authorization_middleware.py` — middleware that runs on every request
- `rest_channel_service_client_factory.py` — outbound token acquisition

---

## Troubleshooting

<!-- Note 7: This troubleshooting section maps symptoms to causes using a
     decision-tree approach: start with the most visible symptom (bot doesn't
     respond), check the broadest cause first (is it running?), then narrow
     down.  The 502 Bad Gateway section is particularly important — it's the
     most common failure mode and almost always means a Python import error
     or missing environment variable.  -->

### Bot doesn't respond in webchat
1. Check App Service is running: `az webapp show --name azweb53i66j2neilcy --resource-group rg-prism-parser-bot --query "state"`
2. Check logs: `az webapp log download --name azweb53i66j2neilcy --resource-group rg-prism-parser-bot --log-file logs.zip`
3. Look for errors in `LogFiles/*default_docker.log`

### JWT/Auth errors
1. Verify all `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__*` env vars are set correctly
2. Ensure bot endpoint matches: `az bot show --name PrismParserBot --resource-group rg-prism-parser-bot --query "properties.endpoint"`
3. Check that `microsoft-agents-authentication-msal` is in requirements.txt

### AI agent not responding (slash commands work)
1. Verify Azure OpenAI env vars are set
2. Check that `openai>=1.30.0` is in requirements.txt
3. The AI agent fails gracefully — if unavailable, the legacy slash-command router handles requests

### Deployment fails
1. Ensure `SCM_DO_BUILD_DURING_DEPLOYMENT=true` is set
2. Check that the ZIP was built with Python (forward slashes), not PowerShell
3. Verify all dependencies in requirements.txt have valid version constraints
4. Check Oryx build logs in the downloaded log ZIP under `LogFiles/`

### 502 Bad Gateway
1. Usually means the Python process crashed during startup
2. Check `*default_docker.log` for the specific error
3. Common causes: missing dependency, import error, missing env var

---

## Timeline of Deployment Fixes

<!-- Note 8: This timeline shows all 6 fixes were applied on the same day
     (March 22, 2026) in a single deployment cycle.  Recording timestamps
     in deployment docs helps with incident response — if the bot breaks again,
     you can correlate the failure time with deployment history to identify
     whether a new deployment caused the regression.  -->

| Date | Issue | Fix | Impact |
|------|-------|-----|--------|
| March 22, 2026 | `MissingCryptographyError` | Added `cryptography>=42.0.0` to requirements.txt | Bot could start but JWT validation failed |
| March 22, 2026 | Missing `startup.sh` | Created startup script | App Service couldn't start Python process |
| March 22, 2026 | Missing Azure OpenAI env vars | Added 4 settings via az CLI | AI agent unavailable, only slash commands worked |
| March 22, 2026 | `Invalid audience` JWT error | Replaced `AgentAuthConfiguration(anonymous_allowed=True)` with `MsalConnectionManager.get_default_connection_configuration()` | Bot received messages but rejected them all |
| March 22, 2026 | `NoneType` connection manager | Added `MsalConnectionManager` + `CloudAdapter(connection_manager=...)` | Bot validated messages but crashed when replying |
| March 22, 2026 | Bot endpoint pointing to dev tunnel | Restored to production URL | Bot unreachable from Azure Bot Service |

All fixes applied together in a single deployment cycle. The bot has been fully functional since.

### v4 Updates (Post-March 2026)

| Feature | Details |
|---------|---------|
| **7 new tool functions** | `list_raw_datasets`, `show_raw_dataset`, `show_source_code`, `plot_raw`, `plot_fitted`, `plot_summary`, `merge_files` |
| **Plotting pipeline** | matplotlib/seaborn charts generated server-side via `prism_extractor/plotting/` |
| **Inline plot images** | Plots served via `/plots/{filename}` endpoint, displayed in Teams via Adaptive Cards |
| **Teams file upload** | Users can drag-and-drop `.prism` files into chat for parsing |
| **File consent cards** | Export files delivered to users via OneDrive file consent flow |
| **OpenTelemetry tracing** | Azure OpenAI calls instrumented with OTLP span/log exporters |
| **Health endpoint** | `GET /health` for Azure App Service health probes |
| **Agent Framework** | `agent-framework==1.0.0rc3` integration for AI Toolkit debugging |
| **Build script hardened** | Extended exclusion lists (`.github`, `memories`, `.claude`, etc.), file extension filters |

---

## Complete Tool Functions List (20 tools)

| # | Tool | Purpose |
|---|------|---------|
| 1 | `list_files` | List available .prism files in the testing/ directory |
| 2 | `parse_file` | Parse a .prism file and return metadata summary |
| 3 | `get_metadata` | Get detailed metadata for a parsed file |
| 4 | `list_tables` | List all data tables in a parsed file |
| 5 | `show_table` | Show contents of a specific data table |
| 6 | `show_long_format` | Show table data in long (tidy) format |
| 7 | `list_analyses` | List all analyses in a parsed file |
| 8 | `show_results` | Show results of a specific analysis |
| 9 | `show_analysis_summary` | Show summary across all analyses |
| 10 | `export_data` | Export table data to CSV |
| 11 | `analyze_file` | Full automated analysis of a .prism file |
| 12 | `list_raw_datasets` | List raw (unprocessed) datasets |
| 13 | `show_raw_dataset` | Show contents of a raw dataset |
| 14 | `show_source_code` | Show the XML source of a .prism element |
| 15 | `plot_raw` | Generate a plot from raw data |
| 16 | `plot_fitted` | Generate a plot with fitted curves |
| 17 | `plot_summary` | Generate a summary plot |
| 18 | `export_analyses` | Export all analyses to files |
| 19 | `export_long` | Export data in long format to CSV |
| 20 | `merge_files` | Merge data from multiple .prism files |
