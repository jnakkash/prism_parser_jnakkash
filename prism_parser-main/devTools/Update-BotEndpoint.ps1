<#
.SYNOPSIS
    Updates the Azure Bot Service messaging endpoint to point to the Dev Tunnel.

.DESCRIPTION
    Reads the tunnel URL from devTools/.env.tunnel and updates the Azure Bot
    registration's messaging endpoint. Requires Azure CLI (az) to be installed
    and logged in.

.PARAMETER ProductionUrl
    If specified, restores the production endpoint instead of using the tunnel.
    Example: -ProductionUrl "https://azweb53i66j2neilcy.azurewebsites.net"
#>

[CmdletBinding()]
param(
    [string]$ProductionUrl  # Restore production endpoint
)

$ErrorActionPreference = "Stop"
$DevToolsDir = $PSScriptRoot
$EnvFile     = Join-Path $DevToolsDir ".env.tunnel"

# Bot registration details (from manifest.json)
$BotId = "c357e3c1-0430-4d7a-83ee-e96f917ec2bf"
$ResourceGroup = ""  # Will try to auto-detect

function Write-Step  { param($msg) Write-Host "`n==> $msg" -ForegroundColor Cyan  }
function Write-OK    { param($msg) Write-Host "    [OK] $msg" -ForegroundColor Green }
function Write-Err   { param($msg) Write-Host "    [X] $msg" -ForegroundColor Red }

# ─── Check Azure CLI ─────────────────────────────────────────────────────
Write-Step "Checking Azure CLI"
if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    Write-Err "Azure CLI (az) not found."
    Write-Host ""
    Write-Host "    Option 1: Install Azure CLI" -ForegroundColor Yellow
    Write-Host "      winget install Microsoft.AzureCLI" -ForegroundColor DarkGray
    Write-Host ""
    Write-Host "    Option 2: Update manually in Azure Portal" -ForegroundColor Yellow
    Write-Host "      1. Go to portal.azure.com" -ForegroundColor DarkGray
    Write-Host "      2. Open your Azure Bot resource" -ForegroundColor DarkGray
    Write-Host "      3. Settings > Configuration" -ForegroundColor DarkGray
    Write-Host "      4. Update 'Messaging endpoint'" -ForegroundColor DarkGray
    Write-Host ""
    exit 1
}
Write-OK "Azure CLI found"

# Check login
$account = az account show 2>&1 | ConvertFrom-Json -ErrorAction SilentlyContinue
if (-not $account) {
    Write-Err "Not logged in to Azure CLI. Run:  az login"
    exit 1
}
Write-OK "Logged in as: $($account.user.name) ($($account.name))"

# ─── Determine the endpoint URL ──────────────────────────────────────────
if ($ProductionUrl) {
    $endpoint = "$ProductionUrl/api/messages"
    Write-Step "Restoring production endpoint"
} else {
    Write-Step "Reading tunnel URL"
    if (-not (Test-Path $EnvFile)) {
        Write-Err "No tunnel info found at $EnvFile. Run Start-TeamsDev.ps1 first."
        exit 1
    }
    $envContent = Get-Content $EnvFile -Raw
    $endpoint = ($envContent | Select-String "MESSAGING_ENDPOINT=(.+)").Matches.Groups[1].Value.Trim()
    if (-not $endpoint) {
        Write-Err "Could not parse MESSAGING_ENDPOINT from $EnvFile"
        exit 1
    }
}
Write-OK "Endpoint: $endpoint"

# ─── Find the Bot resource ───────────────────────────────────────────────
Write-Step "Finding Azure Bot resource (Bot ID: $BotId)"

# Search for the bot across all resource groups
$botResources = az resource list --resource-type "Microsoft.BotService/botServices" --query "[?name=='$BotId' || properties.msaAppId=='$BotId']" 2>&1 | ConvertFrom-Json -ErrorAction SilentlyContinue

if (-not $botResources -or $botResources.Count -eq 0) {
    # Try searching by name patterns
    $botResources = az resource list --resource-type "Microsoft.BotService/botServices" 2>&1 | ConvertFrom-Json -ErrorAction SilentlyContinue
}

if ($botResources -and $botResources.Count -gt 0) {
    $bot = $botResources[0]
    $ResourceGroup = $bot.resourceGroup
    $botName = $bot.name
    Write-OK "Found bot '$botName' in resource group '$ResourceGroup'"
} else {
    Write-Err "Could not auto-detect the Azure Bot resource."
    Write-Host ""
    Write-Host "    Please update manually:" -ForegroundColor Yellow
    Write-Host "    1. Azure Portal > Bot Services > Configuration" -ForegroundColor DarkGray
    Write-Host "    2. Set Messaging endpoint to: $endpoint" -ForegroundColor DarkGray
    Write-Host ""
    exit 1
}

# ─── Update the messaging endpoint ───────────────────────────────────────
Write-Step "Updating messaging endpoint"

az bot update --name $botName --resource-group $ResourceGroup --endpoint $endpoint 2>&1 | Out-Null
if ($LASTEXITCODE -eq 0) {
    Write-OK "Messaging endpoint updated to: $endpoint"
} else {
    Write-Err "Failed to update endpoint via Azure CLI."
    Write-Host "    Update manually in Azure Portal > Bot Services > Configuration" -ForegroundColor Yellow
    Write-Host "    Messaging endpoint: $endpoint" -ForegroundColor DarkGray
    exit 1
}

Write-Host ""
if ($ProductionUrl) {
    Write-Host "    Production endpoint restored." -ForegroundColor Green
} else {
    Write-Host "    Bot now points to your local Dev Tunnel!" -ForegroundColor Green
    Write-Host "    Start the server with: python app.py" -ForegroundColor DarkGray
}
Write-Host ""
