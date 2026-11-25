---
name: deploy-azure
description: 'Deploy the Prism Parser bot to Azure App Service with known pitfalls handled automatically.'
---

# Deploy to Azure

Deploy the Prism Parser bot to Azure App Service. This skill encapsulates the build-and-deploy workflow with all known pitfalls baked in.

## Prerequisites

- Azure CLI authenticated (`az login`)
- App Service already provisioned (resource group: `prism-parser-rg`, app: `prism-parser-bot`)
- Environment variables configured in App Service → Settings → Application Settings

## Workflow

### 1. Build the Deployment ZIP

Run the build script which handles all exclusions and produces a clean deployment artifact:

```bash
cd prism_parser-main
python devTools/build_zip.py
```

This creates `devTools/build/deploy.zip` with:
- Production `requirements.txt` (dev packages stripped)
- All source files (excluding venv, .git, tests, docs, etc.)
- Test `.prism` files from `testing/` (needed at runtime)
- Forward slashes in all archive paths (Linux compatibility)

### 2. Verify the ZIP

```bash
python -c "import zipfile; zf=zipfile.ZipFile('devTools/build/deploy.zip'); print(f'{len(zf.namelist())} files'); [print(f) for f in sorted(zf.namelist()) if f in ['app.py','startup.sh','requirements.txt']]"
```

Confirm `startup.sh`, `app.py`, and `requirements.txt` are present.

### 3. Deploy

```bash
az webapp deployment source config-zip \
  --resource-group prism-parser-rg \
  --name prism-parser-bot \
  --src devTools/build/deploy.zip
```

The app setting `SCM_DO_BUILD_DURING_DEPLOYMENT=true` must be set so Kudu runs `pip install`.

### 4. Verify Deployment

```bash
az webapp log tail --resource-group prism-parser-rg --name prism-parser-bot
```

Look for `aiohttp server started on port 8000` in the logs.

## Known Pitfalls

| Pitfall | Solution |
|---|---|
| PowerShell `Compress-Archive` creates backslash paths | Always use Python `zipfile` (the build script handles this) |
| `startup.sh` missing `PYTHONPATH` | Must contain `export PYTHONPATH="/home/site/wwwroot"` before `python app.py` |
| `cryptography` not in requirements | It's a hidden PyJWT RS256 dependency — already in `requirements.txt` |
| `CloudAdapter()` without `connection_manager` | Crashes on outbound replies — must pass `MsalConnectionManager` |
| `anonymous_allowed=True` on Azure | Bot Framework always sends Auth header — this setting is ignored |
| Port mismatch | Azure expects `PORT=8000` (set in App Settings); local uses 3978 |

## Required Environment Variables

Set these in App Service → Configuration → Application Settings:

```
PORT=8000
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com/
AZURE_OPENAI_API_KEY=<key>
AZURE_OPENAI_DEPLOYMENT_NAME=<deployment>
AZURE_OPENAI_API_VERSION=2024-12-01-preview
BOT_ENDPOINT=https://prism-parser-bot.azurewebsites.net
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID=<app-id>
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET=<secret>
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID=<tenant>
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__AUTHORITY=https://login.microsoftonline.com
SCM_DO_BUILD_DURING_DEPLOYMENT=true
```

## Reference

- Full deployment post-mortem: [docs/DEPLOY_README.md](../../docs/DEPLOY_README.md)
- Build script: [devTools/build_zip.py](../../devTools/build_zip.py)
- Startup script: [startup.sh](../../startup.sh)
