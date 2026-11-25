# Sideloading the Prism Parser Bot in Microsoft Teams

This document records the full end-to-end process executed on **May 1, 2026** to test the Prism Parser bot locally via Microsoft Teams sideloading.

---

## Architecture

```
Microsoft Teams  →  Azure Bot Service  →  Dev Tunnel  →  localhost:3978 (Python bot)
```

Azure Bot Service acts as a message broker — it receives messages from Teams, authenticates them (adding a JWT Bearer token), and forwards them to whatever URL is configured as the **messaging endpoint**. The dev tunnel gives your local machine a public HTTPS URL so Azure Bot Service can reach it.

---

## Prerequisites Verified

| Requirement | Command | Result |
|---|---|---|
| Dev Tunnel CLI | `devtunnel --version` | v1.0.1516 installed |
| Dev Tunnel login | `devtunnel user login` | Logged in as `jacques.nakkash@dualitastx.com` |
| Python venv | `.venv\Scripts\python.exe` | Exists at `prism_parser-main\.venv\` |
| `.env` credentials | `Test-Path .env` | `True` — Azure Bot + Azure OpenAI keys configured |
| Azure CLI | `az account show` | Logged in as `jacques.nakkash@dualitastx.com` (Azure subscription 1) |
| Teams sideloading | Teams Admin Center | Must be enabled by tenant admin (or use M365 Dev Program tenant) |

---

## Step 1: Create the Dev Tunnel and Package the Manifest

**Command:**
```powershell
cd "c:\Users\Jacques Nakkash\Documents\python\prism_parser_JN\prism_parser-main"
.\devTools\Start-TeamsDev.ps1 -Setup -SkipServer
```

The `-Setup` flag creates a new persistent tunnel (only needed the first time). The `-SkipServer` flag skips starting the Python server so we can run it separately.

**What it did:**
1. Ran preflight checks (dev tunnel CLI, login, Python venv)
2. Created persistent tunnel `prism-parser-dev` with anonymous access on port 3978
3. Started the tunnel host in a background window
4. Packaged `appManifest/` into `devTools/build/PrismParser.zip` (4,629 bytes) using `build_teams_zip.py`
5. Saved tunnel info to `devTools/.env.tunnel`

**Output:**
```
Tunnel ID: prism-parser-dev.use
Port Number: 3978
Protocol: http
Bot ID: c357e3c1-0430-4d7a-83ee-e96f917ec2bf
App package created: devTools/build/PrismParser.zip
```

---

## Step 2: Host the Dev Tunnel

After the setup script exited, we re-hosted the tunnel as a persistent async process:

**Command:**
```powershell
devtunnel host prism-parser-dev --allow-anonymous
```

**Output:**
```
Hosting port: 3978
Connect via browser: https://f86ghnmd-3978.use.devtunnels.ms
Inspect network activity: https://f86ghnmd-3978-inspect.use.devtunnels.ms

Ready to accept connections for tunnel: prism-parser-dev.use
```

**Important:** The actual tunnel URL (`https://f86ghnmd-3978.use.devtunnels.ms`) differed from the URL the setup script predicted (`https://prism-parser-dev-3978.use.devtunnels.ms`). The `devtunnel host` output is the real URL. We updated `devTools/.env.tunnel` to reflect the correct URL:

```env
TUNNEL_URL=https://f86ghnmd-3978.use.devtunnels.ms
MESSAGING_ENDPOINT=https://f86ghnmd-3978.use.devtunnels.ms/api/messages
TUNNEL_NAME=prism-parser-dev
```

---

## Step 3: Start the Bot Server

In a separate terminal:

**Command:**
```powershell
cd "c:\Users\Jacques Nakkash\Documents\python\prism_parser_JN\prism_parser-main"
& ".venv\Scripts\python.exe" app.py
```

**Output:**
```
======== Running on http://0.0.0.0:3978 ========
(Press CTRL+C to quit)
```

The bot server is now listening on port 3978 on all interfaces.

---

## Step 4: Update the Azure Bot Messaging Endpoint

The Azure Bot Service needs to know to route messages to your dev tunnel instead of the production Azure Web App.

**Command:**
```powershell
.\devTools\Update-BotEndpoint.ps1
```

**What it did:**
1. Read the tunnel URL from `devTools/.env.tunnel`
2. Found the Azure Bot resource `PrismParserBot` in resource group `rg-prism-parser-bot`
3. Updated the messaging endpoint via Azure CLI

**Output:**
```
==> Checking Azure CLI
    [OK] Azure CLI found
    [OK] Logged in as: jacques.nakkash@dualitastx.com (Azure subscription 1)

==> Reading tunnel URL
    [OK] Endpoint: https://f86ghnmd-3978.use.devtunnels.ms/api/messages

==> Finding Azure Bot resource (Bot ID: c357e3c1-0430-4d7a-83ee-e96f917ec2bf)
    [OK] Found bot 'PrismParserBot' in resource group 'rg-prism-parser-bot'

==> Updating messaging endpoint
    [OK] Messaging endpoint updated to: https://f86ghnmd-3978.use.devtunnels.ms/api/messages
```

**Manual alternative (Azure Portal):**
1. Go to [portal.azure.com](https://portal.azure.com)
2. Open **Azure Bot** resource → **Settings** → **Configuration**
3. Set **Messaging endpoint** to: `https://f86ghnmd-3978.use.devtunnels.ms/api/messages`
4. Click **Apply**

---

## Step 5: Verify End-to-End Connectivity

Sent a raw POST to the bot endpoint through the dev tunnel:

**Command:**
```powershell
Invoke-WebRequest -Uri "https://f86ghnmd-3978.use.devtunnels.ms/api/messages" `
  -Method POST -ContentType "application/json" -Body '{}' -UseBasicParsing
```

**Result:** Returned `{"error": "Authorization header not found"}` — this is **correct behavior**. The bot expects a JWT Bearer token from Azure Bot Service, which a raw POST doesn't include. This confirms the tunnel is forwarding traffic to the local server and the server is responding.

---

## Step 6: Sideload the App into Teams

1. Open **Microsoft Teams** (desktop app or https://teams.microsoft.com)
2. Click **Apps** in the left sidebar
3. Click **Manage your apps** (bottom left)
4. Click **Upload an app** → **Upload a custom app**
5. Select `devTools/build/PrismParser.zip`
6. Click **Add**
7. Find "Prism Parser" in the chat list and start messaging

---

## What You Can Test in Real Teams (vs. Playground)

| Feature | M365 Agents Playground | Real Teams |
|---|:---:|:---:|
| Text messages | Yes | Yes |
| File attachments (.prism upload) | Simulated | **Real file consent flow** |
| Adaptive Cards rendering | Basic | **Native Teams rendering** |
| Slash commands in compose box | No | Yes |
| @mention in channels | No | Yes |
| Group chat scoping | No | Yes |
| Mobile Teams testing | No | Yes |
| SSO / auth flows | No | Yes |

---

## Teardown: Restore Production Endpoint

**This is critical — if you forget, the production bot stops responding.**

```powershell
.\devTools\Update-BotEndpoint.ps1 -ProductionUrl "https://azweb53i66j2neilcy.azurewebsites.net"
```

This sets the messaging endpoint back to `https://azweb53i66j2neilcy.azurewebsites.net/api/messages`.

Then stop the tunnel:
```powershell
.\devTools\Stop-TeamsDev.ps1
```

Or to delete the tunnel entirely:
```powershell
.\devTools\Stop-TeamsDev.ps1 -Delete
```

---

## Running Processes Summary

| Process | Terminal | Purpose |
|---|---|---|
| `devtunnel host prism-parser-dev --allow-anonymous` | Async terminal | Exposes localhost:3978 via public HTTPS URL |
| `python app.py` | Async terminal | Bot server on port 3978 |

Both must remain running for the bot to work in Teams. Press `Ctrl+C` in each terminal to stop.

---

## Troubleshooting

| Problem | Solution |
|---|---|
| "Upload custom apps" not available in Teams | Admin must enable sideloading in Teams Admin Center |
| Bot doesn't respond in Teams | Verify messaging endpoint in Azure Portal matches the tunnel URL |
| Tunnel URL changed after restart | Re-run `Update-BotEndpoint.ps1` or update manually in Azure Portal |
| "Tunnel not found" error | Run `Start-TeamsDev.ps1 -Setup` to create a new tunnel |
| Bot returns 401 Unauthorized | Check `APP_ID`/`APP_PASSWORD` in `.env` match the Azure Bot registration |
| File upload doesn't trigger bot | Ensure `"supportsFiles": true` in `appManifest/manifest.json` |
| Tunnel URL in `.env.tunnel` doesn't match actual URL | Check `devtunnel host` output and update `.env.tunnel` manually |

---

## Key Files

| File | Purpose |
|---|---|
| `devTools/Start-TeamsDev.ps1` | Create tunnel + package manifest + start server |
| `devTools/Stop-TeamsDev.ps1` | Stop tunnel and clean up |
| `devTools/Update-BotEndpoint.ps1` | Update Azure Bot endpoint to tunnel or production URL |
| `devTools/build_teams_zip.py` | Package `appManifest/` into sideloadable Teams ZIP |
| `devTools/.env.tunnel` | Auto-generated tunnel URL (gitignored) |
| `devTools/build/PrismParser.zip` | Teams sideload package |
| `appManifest/manifest.json` | Teams app manifest (Bot ID, scopes, commands) |
| `app.py` | Bot application entry point |
| `start_server.py` | aiohttp server bootstrap (port 3978) |
