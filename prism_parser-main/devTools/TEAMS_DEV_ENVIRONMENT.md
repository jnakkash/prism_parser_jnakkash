<!-- Note 1: This guide enables "inner loop" development — the rapid code-test-debug
     cycle where you run the bot locally but test it through the real Teams client.
     This is different from deploying to Azure for every test ("outer loop"), which
     is slow and expensive.  The key enabler is a "dev tunnel" — a reverse proxy
     that gives your local machine a public HTTPS URL so Azure Bot Service can
     reach it.  Microsoft's dev tunnel service is free for development use.  -->

# Teams Local Development Environment

This guide sets up a **real Microsoft Teams testing environment** for the Prism Parser bot — not a simulator, but your actual Teams client talking to the bot running on your local machine.

## How It Works

<!-- Note 2: The architecture diagram below shows a three-hop path:
     Teams → Azure Bot Service → Dev Tunnel → localhost.  Azure Bot Service
     acts as a message broker — it receives messages from Teams, authenticates
     them (adding a JWT Bearer token), and forwards them to whatever URL is
     configured as the "messaging endpoint."  The dev tunnel terminates HTTPS
     and forwards plain HTTP to port 3978 on your machine.  This is why
     changing the tunnel URL requires updating the Bot Service endpoint.  -->

```
┌──────────────────┐     HTTPS     ┌─────────────────┐     HTTP      ┌──────────────────┐
│  Microsoft Teams  │ ──────────> │   Dev Tunnel     │ ──────────> │  localhost:3978   │
│  (Desktop/Web)    │ <────────── │   (public URL)   │ <────────── │  Python bot       │
└──────────────────┘              └─────────────────┘              └──────────────────┘
                                         ▲
                                         │
                              Azure Bot Service routes
                              messages to this URL
```

Teams → Azure Bot Service → Dev Tunnel → your local `app.py` on port 3978.

## Prerequisites

| Requirement | Status | Install |
|---|---|---|
| **Dev Tunnel CLI** | ✅ Already installed | `winget install Microsoft.devtunnel` |
| **Dev Tunnel login** | ✅ Logged in | `devtunnel user login` |
| **Python venv** | ✅ Exists at `.venv/` | `python -m venv .venv && pip install -r requirements.txt` |
| **Azure Bot Service** | Your bot ID: `c357e3c1-0430-4d7a-83ee-e96f917ec2bf` | Already registered |
| **.env credentials** | Azure OpenAI keys | See `.env.sample` below |
| **Teams tenant** | Custom app upload enabled | Admin must enable sideloading |
| **Azure CLI** (optional) | For auto-updating bot endpoint | `winget install Microsoft.AzureCLI` |

### Enable Sideloading in Your Tenant

<!-- Note 3: "Sideloading" means installing a Teams app from a local ZIP file
     rather than from the Microsoft Teams App Store.  This is disabled by default
     in enterprise tenants for security — it prevents users from installing
     unvetted apps.  For development, you need an admin to enable it or use a
     free Microsoft 365 Developer Program tenant (developer.microsoft.com/en-us/
     microsoft-365/dev-program) which has sideloading enabled by default.  -->

Your Microsoft 365 admin must enable custom app upload. Check:
1. **Teams Admin Center** → `teams.microsoft.com/admin`
2. **Teams apps** → **Setup policies** → **Global (Org-wide default)**
3. Enable **"Upload custom apps"**

If you have a **Microsoft 365 Developer Program** account (free), sideloading is enabled by default.

---

## Quick Start (3 steps)

### Step 1: Start the Dev Environment

```powershell
# FIRST TIME ONLY — creates the persistent tunnel:
.\devTools\Start-TeamsDev.ps1 -Setup

# SUBSEQUENT RUNS — reuses the tunnel:
.\devTools\Start-TeamsDev.ps1
```

This will:
- Start a Dev Tunnel exposing port 3978 to the internet
- Package the app manifest into `devTools/build/PrismParser.zip`
- Start the Python bot server
- Print the tunnel URL and messaging endpoint

### Step 2: Update Azure Bot Messaging Endpoint

The script prints your tunnel URL. You need to tell Azure Bot Service to route messages to it.

**Option A — Azure CLI (automated):**
```powershell
.\devTools\Update-BotEndpoint.ps1
```

**Option B — Azure Portal (manual):**
1. Go to [Azure Portal](https://portal.azure.com)
2. Open your **Azure Bot** resource (search for "Bot" or the bot name)
3. **Settings** → **Configuration**
4. Set **Messaging endpoint** to: `https://<your-tunnel-id>-3978.<cluster>.devtunnels.ms/api/messages`
5. Click **Apply**

> **Important:** Each time you create a new tunnel, the URL changes and you must update the endpoint again. Using the `-Setup` flag only once avoids this — subsequent runs reuse the same tunnel.

### Step 3: Sideload the App into Teams

1. Open **Microsoft Teams** (desktop app or web: https://teams.microsoft.com)
2. Click **Apps** in the left sidebar
3. Click **Manage your apps** (bottom left)
4. Click **Upload an app** → **Upload a custom app**
5. Select `devTools/build/PrismParser.zip`
6. Click **Add**
7. Start chatting with "Prism Parser" — it's your local bot!

---

## What You Can Test

Unlike the M365 Agents Playground, testing in real Teams gives you:

| Feature | Playground | Real Teams |
|---|:---:|:---:|
| Text messages | ✅ | ✅ |
| File attachments (.prism upload) | ❌ Simulated | ✅ **Real Teams file consent** |
| Adaptive Cards rendering | ❌ Basic | ✅ **Native Teams rendering** |
| Slash commands in compose box | ❌ | ✅ **Command menu popup** |
| @mention in channels | ❌ | ✅ |
| Group chat scoping | ❌ | ✅ |
| File consent flow UI | ❌ | ✅ **Real consent card** |
| Mobile Teams testing | ❌ | ✅ |
| SSO / auth flows | ❌ | ✅ |

---

## Workflow: Test a .prism File Upload

<!-- Note 4: The file upload flow in Teams is more complex than simple HTTP POST.
     Teams uses a "file consent card" pattern: (1) user attaches a file,
     (2) bot receives a fileConsentCard invoke with metadata, (3) bot responds
     with an Adaptive Card asking user to confirm upload, (4) user clicks Accept,
     (5) Teams provides a download URL, (6) bot downloads the file.  This
     consent flow cannot be tested in the M365 Agents Playground — only in real
     Teams.  See the "File consent flow UI" row in the comparison table above.  -->

1. Start the dev environment (Step 1 above)
2. Open Teams → find "Prism Parser" in chat
3. Drag-and-drop a `.prism` file into the chat
4. The bot receives the file attachment → downloads it → parses it
5. Reply with natural language: "Show me the survival table"
6. The AI agent calls the right tool function and responds

Watch the terminal output for the full request/response flow with debug logging.

---

## Reference

### Script Reference

| Script | Purpose |
|---|---|
| `Start-TeamsDev.ps1` | Start tunnel + package manifest + run server |
| `Start-TeamsDev.ps1 -Setup` | First-time setup (creates persistent tunnel) |
| `Start-TeamsDev.ps1 -SkipServer` | Start tunnel only (run server separately) |
| `Start-TeamsDev.ps1 -NoPackage` | Skip manifest packaging (use existing ZIP) |
| `Stop-TeamsDev.ps1` | Stop the tunnel host process |
| `Stop-TeamsDev.ps1 -Delete` | Stop and delete the tunnel |
| `Update-BotEndpoint.ps1` | Update Azure Bot endpoint to tunnel URL |
| `Update-BotEndpoint.ps1 -ProductionUrl "https://..."` | Restore production endpoint |
| `build_teams_zip.py` | Package `appManifest/` into a sideload-ready Teams ZIP |

### Restoring Production Endpoint

<!-- Note 5: This step is critical and easy to forget.  If you leave the
     messaging endpoint pointing to your dev tunnel after you stop developing,
     the production bot will stop responding because the tunnel is down.  The
     -ProductionUrl flag on Update-BotEndpoint.ps1 provides a one-command
     way to switch back.  A common practice is to add a "tear-down" checklist
     to your development workflow to prevent this.  -->

When done testing locally, point the bot back to production:

```powershell
# Via script:
.\devTools\Update-BotEndpoint.ps1 -ProductionUrl "https://azweb53i66j2neilcy.azurewebsites.net"

# Or manually in Azure Portal → Bot Services → Configuration → Messaging endpoint:
# https://azweb53i66j2neilcy.azurewebsites.net/api/messages
```

### File Structure

```
devTools/
├── Start-TeamsDev.ps1          # Start the full dev environment
├── Stop-TeamsDev.ps1           # Stop tunnel and clean up
├── Update-BotEndpoint.ps1      # Update Azure Bot messaging endpoint
├── build_teams_zip.py          # Package appManifest/ into Teams sideload ZIP
├── build_zip.py                # Package project into Azure deployment ZIP
├── TEAMS_DEV_ENVIRONMENT.md    # This file
├── .env.tunnel                 # Auto-generated tunnel URL (gitignored)
└── build/
    ├── manifest.json           # Clean JSON (comments stripped)
    ├── color.png               # 192×192 app icon
    ├── outline.png             # 32×32 outline icon
    ├── PrismParser.zip         # Teams sideload package (manifest + icons)
    └── deploy.zip              # Azure deployment package (full app)
```

### Troubleshooting

| Problem | Solution |
|---|---|
| "Upload custom apps" not available | Admin must enable sideloading in Teams Admin Center |
| Bot doesn't respond in Teams | Check that messaging endpoint in Azure Bot matches the tunnel URL |
| Tunnel URL changed | Re-run `Update-BotEndpoint.ps1` or update manually in Azure Portal |
| "Tunnel not found" | Run `Start-TeamsDev.ps1 -Setup` to create a new tunnel |
| Bot returns 401 Unauthorized | Check APP_ID/APP_PASSWORD in `.env` match the Azure Bot registration |
| File upload doesn't trigger bot | Ensure `"supportsFiles": true` is in manifest.json (already set) |
| Azure CLI `az bot update` fails | Update endpoint manually in Azure Portal instead |

### .env.sample

<!-- Note 6: The double-underscore separator (CONNECTIONS__SERVICE_CONNECTION__
     SETTINGS__*) is a Microsoft convention for representing nested configuration
     in flat environment variables.  It maps to a nested JSON structure:
     {"connections": {"serviceConnection": {"settings": {"clientId": "..."}}}}.
     The M365 Agents SDK parses these env vars using load_configuration_from_env()
     which splits on "__" and builds the nested dict.  Never commit these values
     to source control — use .env files (gitignored) or Azure Key Vault.  -->

```env
# Azure Bot Framework credentials (from Entra ID app registration)
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID=c357e3c1-0430-4d7a-83ee-e96f917ec2bf
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET=<your-client-secret>
CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID=<your-tenant-id>

# Azure OpenAI (for the AI agent)
AZURE_OPENAI_ENDPOINT=https://ms365sdk-resource.openai.azure.com/
AZURE_OPENAI_API_KEY=<your-api-key>
AZURE_OPENAI_DEPLOYMENT_NAME=gpt-4o
AZURE_OPENAI_API_VERSION=2024-12-01-preview
```
