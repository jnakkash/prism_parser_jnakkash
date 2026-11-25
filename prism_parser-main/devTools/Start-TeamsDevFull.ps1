<#
.SYNOPSIS
    One-click start: Dev Tunnel + Bot Server + Azure Bot Endpoint update.

.DESCRIPTION
    Runs the complete sequence to test the Prism Parser bot in Microsoft Teams:

    1. Starts (or reuses) the Dev Tunnel on port 3978
    2. Reads the ACTUAL tunnel URL from the host output (not a predicted URL)
    3. Updates the Azure Bot messaging endpoint to the tunnel URL
    4. Starts the Python bot server

    When the server is stopped (Ctrl+C), the tunnel is also stopped.

    FIRST-TIME SETUP:
      .\devTools\Start-TeamsDevFull.ps1 -Setup

    SUBSEQUENT RUNS:
      .\devTools\Start-TeamsDevFull.ps1

.NOTES
    Prerequisites:
    - Dev Tunnel CLI: winget install Microsoft.devtunnel
    - Dev Tunnel login: devtunnel user login
    - Azure CLI installed and logged in: az login
    - Python venv with deps: .venv\Scripts\pip.exe install -r requirements.txt
    - .env file with Azure OpenAI and Bot credentials
#>

[CmdletBinding()]
param(
    [switch]$Setup  # First-time: create a new persistent tunnel
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$DevToolsDir = $PSScriptRoot
$EnvFile     = Join-Path $DevToolsDir ".env.tunnel"
$TunnelName  = "prism-parser-dev"
$Port        = 3978
$ProductionUrl = "https://azweb53i66j2neilcy.azurewebsites.net"

# ─── Helpers ──────────────────────────────────────────────────────────────
function Write-Step  { param($msg) Write-Host "`n==> $msg" -ForegroundColor Cyan  }
function Write-OK    { param($msg) Write-Host "    [OK] $msg" -ForegroundColor Green }
function Write-Warn  { param($msg) Write-Host "    [!] $msg" -ForegroundColor Yellow }
function Write-Err   { param($msg) Write-Host "    [X] $msg" -ForegroundColor Red; exit 1 }

# ─── 0. Preflight ────────────────────────────────────────────────────────
Write-Step "Checking prerequisites"

if (-not (Get-Command devtunnel -ErrorAction SilentlyContinue)) {
    Write-Err "Dev Tunnel CLI not found. Install: winget install Microsoft.devtunnel"
}
Write-OK "Dev Tunnel CLI found"

devtunnel user show 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Err "Not logged in to Dev Tunnels. Run: devtunnel user login"
}
Write-OK "Dev Tunnel login OK"

if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    Write-Err "Azure CLI not found. Install: winget install Microsoft.AzureCLI"
}
$account = az account show 2>&1 | ConvertFrom-Json -ErrorAction SilentlyContinue
if (-not $account) {
    Write-Err "Not logged in to Azure CLI. Run: az login"
}
Write-OK "Azure CLI: $($account.user.name)"

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    $VenvPython = Join-Path $ProjectRoot "venv\Scripts\python.exe"
}
if (-not (Test-Path $VenvPython)) {
    Write-Err "No Python venv found at .venv/ or venv/"
}
Write-OK "Python: $VenvPython"

# ─── 1. Create or verify tunnel ──────────────────────────────────────────
if ($Setup) {
    Write-Step "Creating persistent Dev Tunnel '$TunnelName'"
    devtunnel delete $TunnelName 2>$null
    devtunnel create $TunnelName --allow-anonymous
    if ($LASTEXITCODE -ne 0) { Write-Err "Failed to create tunnel" }
    devtunnel port create $TunnelName -p $Port --protocol http
    if ($LASTEXITCODE -ne 0) { Write-Err "Failed to add port $Port" }
    Write-OK "Tunnel '$TunnelName' created"
} else {
    devtunnel show $TunnelName 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Err "Tunnel '$TunnelName' not found. Run with -Setup first."
    }
    Write-OK "Tunnel '$TunnelName' exists"
}

# ─── 2. Start tunnel and capture ACTUAL URL ──────────────────────────────
Write-Step "Starting Dev Tunnel"

# Kill any existing tunnel host
Get-Process -Name "devtunnel" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1

# Start tunnel in a background job so we can capture its stdout
$tunnelJob = Start-Job -ScriptBlock {
    param($name)
    devtunnel host $name --allow-anonymous 2>&1
} -ArgumentList $TunnelName

# Wait for the tunnel to print its URL (up to 15 seconds)
$tunnelUrl = ""
$maxWait = 15
$waited = 0
while ($waited -lt $maxWait) {
    Start-Sleep -Seconds 1
    $waited++
    $jobOutput = Receive-Job -Job $tunnelJob -ErrorAction SilentlyContinue
    if ($jobOutput) {
        $outputText = $jobOutput -join "`n"
        # Parse the actual URL from "Connect via browser: https://..."
        if ($outputText -match 'Connect via browser:\s*(https://\S+)') {
            $tunnelUrl = $Matches[1]
            break
        }
    }
}

if (-not $tunnelUrl) {
    # Fallback: kill job and try hosting in a separate window
    Stop-Job -Job $tunnelJob -ErrorAction SilentlyContinue
    Remove-Job -Job $tunnelJob -Force -ErrorAction SilentlyContinue

    Write-Warn "Could not capture URL from job, starting tunnel in new window..."
    $tunnelProc = Start-Process -FilePath "devtunnel" `
        -ArgumentList "host", $TunnelName, "--allow-anonymous" `
        -PassThru -WindowStyle Normal
    Start-Sleep -Seconds 5

    # Try to construct from devtunnel show
    $showLines = devtunnel show $TunnelName 2>&1 | Out-String
    if ($showLines -match 'Tunnel ID\s*:\s*(\S+)') {
        $fullId = $Matches[1]
        $parts = $fullId -split '\.'
        if ($parts.Count -ge 2) {
            $tName   = $parts[0]
            $cluster = $parts[1..($parts.Count-1)] -join '.'
            $tunnelUrl = "https://${tName}-${Port}.${cluster}.devtunnels.ms"
        }
    }
    if (-not $tunnelUrl) {
        Write-Err "Could not determine tunnel URL. Check the tunnel host window."
    }
    Write-Warn "URL constructed from 'devtunnel show' — verify it matches the host window."
} else {
    # Job succeeded — but the job holds the tunnel alive, so we need to
    # move it to a separate process and stop the job.
    Stop-Job -Job $tunnelJob -ErrorAction SilentlyContinue
    Remove-Job -Job $tunnelJob -Force -ErrorAction SilentlyContinue

    # Re-launch in a separate window now that we have the URL
    $tunnelProc = Start-Process -FilePath "devtunnel" `
        -ArgumentList "host", $TunnelName, "--allow-anonymous" `
        -PassThru -WindowStyle Normal
    Start-Sleep -Seconds 2
}

$messagingEndpoint = "$tunnelUrl/api/messages"
Write-OK "Tunnel URL: $tunnelUrl"
Write-OK "Messaging endpoint: $messagingEndpoint"

# Save to .env.tunnel
@"
# Auto-generated by Start-TeamsDevFull.ps1 — $(Get-Date -Format "yyyy-MM-dd HH:mm:ss")
TUNNEL_URL=$tunnelUrl
MESSAGING_ENDPOINT=$messagingEndpoint
TUNNEL_NAME=$TunnelName
"@ | Set-Content -Path $EnvFile -Encoding UTF8
Write-OK "Saved to $EnvFile"

# ─── 3. Update Azure Bot endpoint ────────────────────────────────────────
Write-Step "Updating Azure Bot endpoint to Dev Tunnel"

$botResources = az resource list --resource-type "Microsoft.BotService/botServices" 2>&1 | ConvertFrom-Json -ErrorAction SilentlyContinue
if (-not $botResources -or $botResources.Count -eq 0) {
    Write-Err "No Azure Bot resources found in subscription."
}

$bot = $botResources[0]
$botName = $bot.name
$ResourceGroup = $bot.resourceGroup
Write-OK "Found bot '$botName' in '$ResourceGroup'"

az bot update --name $botName --resource-group $ResourceGroup --endpoint $messagingEndpoint 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Err "Failed to update Azure Bot endpoint."
}
Write-OK "Azure Bot endpoint updated"

# ─── 4. Start the bot server ─────────────────────────────────────────────
Write-Step "Starting Prism Parser bot on port $Port"
Write-Host "    Press Ctrl+C to stop the server" -ForegroundColor DarkGray
Write-Host ""

Push-Location $ProjectRoot
try {
    & $VenvPython app.py
}
finally {
    Pop-Location

    # ─── Cleanup on exit ──────────────────────────────────────────────
    Write-Step "Shutting down"

    # Stop tunnel
    if ($tunnelProc -and -not $tunnelProc.HasExited) {
        $tunnelProc | Stop-Process -Force -ErrorAction SilentlyContinue
        Write-OK "Dev Tunnel stopped"
    }
    Get-Process -Name "devtunnel" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

    # Restore production endpoint
    Write-Host ""
    Write-Step "Restoring production endpoint"
    $prodEndpoint = "$ProductionUrl/api/messages"
    az bot update --name $botName --resource-group $ResourceGroup --endpoint $prodEndpoint 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-OK "Restored: $prodEndpoint"
    } else {
        Write-Warn "Could not restore endpoint. Run manually:"
        Write-Host "    .\devTools\Update-BotEndpoint.ps1 -ProductionUrl `"$ProductionUrl`"" -ForegroundColor DarkGray
    }

    Write-Host ""
    Write-Host "    All cleaned up. Bot is back to production." -ForegroundColor Green
    Write-Host ""
}
