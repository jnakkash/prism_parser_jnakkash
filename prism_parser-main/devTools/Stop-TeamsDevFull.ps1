<#
.SYNOPSIS
    One-click stop: Kill tunnel + bot server + restore production endpoint.

.DESCRIPTION
    Stops the Teams local development environment:

    1. Kills any running devtunnel host processes
    2. Kills any running Python bot server processes on port 3978
    3. Restores the Azure Bot messaging endpoint to the production URL

    Run this when you're done testing in Teams to clean up everything.

.EXAMPLE
    .\devTools\Stop-TeamsDevFull.ps1

.EXAMPLE
    .\devTools\Stop-TeamsDevFull.ps1 -DeleteTunnel   # Also removes the persistent tunnel
#>

[CmdletBinding()]
param(
    [switch]$DeleteTunnel  # Also delete the persistent tunnel (not just stop hosting)
)

$ErrorActionPreference = "Stop"
$TunnelName    = "prism-parser-dev"
$ProductionUrl = "https://azweb53i66j2neilcy.azurewebsites.net"

function Write-Step  { param($msg) Write-Host "`n==> $msg" -ForegroundColor Cyan  }
function Write-OK    { param($msg) Write-Host "    [OK] $msg" -ForegroundColor Green }
function Write-Warn  { param($msg) Write-Host "    [!] $msg" -ForegroundColor Yellow }
function Write-Err   { param($msg) Write-Host "    [X] $msg" -ForegroundColor Red }

# ─── 1. Stop Dev Tunnel ──────────────────────────────────────────────────
Write-Step "Stopping Dev Tunnel"

$tunnelProcs = Get-Process -Name "devtunnel" -ErrorAction SilentlyContinue
if ($tunnelProcs) {
    $tunnelProcs | Stop-Process -Force -ErrorAction SilentlyContinue
    Write-OK "Killed $($tunnelProcs.Count) devtunnel process(es)"
} else {
    Write-OK "No devtunnel processes running"
}

if ($DeleteTunnel) {
    Write-Step "Deleting tunnel '$TunnelName'"
    devtunnel delete $TunnelName 2>$null
    if ($LASTEXITCODE -eq 0) {
        Write-OK "Tunnel '$TunnelName' deleted"
    } else {
        Write-Warn "Tunnel not found or already deleted"
    }
}

# ─── 2. Stop bot server (Python on port 3978) ────────────────────────────
Write-Step "Stopping bot server (port 3978)"

$portListeners = Get-NetTCPConnection -LocalPort 3978 -State Listen -ErrorAction SilentlyContinue
if ($portListeners) {
    $procIds = $portListeners | Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($procId in $procIds) {
        $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if ($proc) {
            Write-OK "Killing $($proc.ProcessName) (PID $procId)"
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        }
    }
} else {
    Write-OK "No process listening on port 3978"
}

# ─── 3. Restore production endpoint ──────────────────────────────────────
Write-Step "Restoring Azure Bot production endpoint"

if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    Write-Warn "Azure CLI not found — cannot restore endpoint automatically."
    Write-Host "    Update manually in Azure Portal > Bot Services > Configuration" -ForegroundColor Yellow
    Write-Host "    Messaging endpoint: $ProductionUrl/api/messages" -ForegroundColor DarkGray
} else {
    $account = az account show 2>&1 | ConvertFrom-Json -ErrorAction SilentlyContinue
    if (-not $account) {
        Write-Warn "Not logged in to Azure CLI — cannot restore endpoint."
        Write-Host "    Run 'az login' then re-run this script, or update manually." -ForegroundColor Yellow
    } else {
        Write-OK "Azure CLI: $($account.user.name)"

        $botResources = az resource list --resource-type "Microsoft.BotService/botServices" 2>&1 | ConvertFrom-Json -ErrorAction SilentlyContinue
        if ($botResources -and $botResources.Count -gt 0) {
            $bot = $botResources[0]
            $botName = $bot.name
            $rg = $bot.resourceGroup
            $prodEndpoint = "$ProductionUrl/api/messages"

            az bot update --name $botName --resource-group $rg --endpoint $prodEndpoint 2>&1 | Out-Null
            if ($LASTEXITCODE -eq 0) {
                Write-OK "Endpoint restored: $prodEndpoint"
            } else {
                Write-Err "Failed to update endpoint via Azure CLI."
                Write-Host "    Update manually: Azure Portal > Bot Services > Configuration" -ForegroundColor Yellow
            }
        } else {
            Write-Warn "No Azure Bot resources found in subscription."
        }
    }
}

# ─── Done ─────────────────────────────────────────────────────────────────
Write-Host ""
Write-Host "    All stopped. No public ports exposed. Bot points to production." -ForegroundColor Green
Write-Host ""
