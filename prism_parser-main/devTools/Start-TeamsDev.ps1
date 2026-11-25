<#
.SYNOPSIS
    Starts the complete Teams local development environment.
    
.DESCRIPTION
    This script automates the full workflow to test the Prism Parser bot
    inside the actual Microsoft Teams client:
    
    1. Creates (or reuses) a persistent Dev Tunnel on port 3978
    2. Packages the Teams app manifest into a .zip for sideloading
    3. Starts the local Python bot server
    4. Prints the tunnel URL and next steps for sideloading

.NOTES
    Prerequisites:
    - Dev Tunnel CLI installed:  winget install Microsoft.devtunnel
    - Dev Tunnel login:          devtunnel user login
    - Python venv with deps:     python -m venv .venv && pip install -r requirements.txt
    - Azure Bot Service registration with Bot ID matching manifest.json
    - .env file with credentials (copy .env.sample → .env and fill in values)
    
    The tunnel URL must be registered as the bot's messaging endpoint
    in Azure Portal → Bot Service → Configuration → Messaging endpoint.
    
    FIRST-TIME SETUP:  Run with -Setup flag to create the tunnel.
    SUBSEQUENT RUNS:   Run without flags to reuse the existing tunnel.
#>

[CmdletBinding()]
param(
    [switch]$Setup,        # First-time: create a new persistent tunnel
    [switch]$SkipServer,   # Don't start the Python server (if running separately)
    [switch]$NoPackage     # Skip manifest packaging
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot  # prism_parser-main/
$DevToolsDir = $PSScriptRoot                      # devTools/
$ManifestDir = Join-Path $ProjectRoot "appManifest"
$EnvFile     = Join-Path $DevToolsDir ".env.tunnel"
$TunnelName  = "prism-parser-dev"
$Port        = 3978

# ─── Colors ───────────────────────────────────────────────────────────────
function Write-Step  { param($msg) Write-Host "`n==> $msg" -ForegroundColor Cyan  }
function Write-OK    { param($msg) Write-Host "    [OK] $msg" -ForegroundColor Green }
function Write-Warn  { param($msg) Write-Host "    [!] $msg" -ForegroundColor Yellow }
function Write-Err   { param($msg) Write-Host "    [X] $msg" -ForegroundColor Red }

# ─── 0.  Preflight checks ────────────────────────────────────────────────
Write-Step "Checking prerequisites"

# Dev Tunnel CLI
if (-not (Get-Command devtunnel -ErrorAction SilentlyContinue)) {
    Write-Err "Dev Tunnel CLI not found. Install with:  winget install Microsoft.devtunnel"
    exit 1
}
Write-OK "Dev Tunnel CLI found"

# Dev Tunnel login
$loginResult = devtunnel user show 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Err "Not logged in to Dev Tunnels. Run:  devtunnel user login"
    exit 1
}
Write-OK "Logged in: $($loginResult -replace 'Logged in as ','')"

# Python venv — check .venv first (project default), then venv as fallback.
# Note: ".venv" is the conventional name used by `python -m venv .venv` and
# VS Code's "Python: Create Environment" command.  The older "venv" name is
# also supported for backwards compatibility.
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    $VenvPython = Join-Path $ProjectRoot "venv\Scripts\python.exe"
}
if (-not (Test-Path $VenvPython)) {
    Write-Warn "No virtual environment found at .venv/ or venv/ — will try system Python"
    $VenvPython = "python"
}
Write-OK "Python: $VenvPython"

# ─── 1.  Dev Tunnel ──────────────────────────────────────────────────────
if ($Setup) {
    Write-Step "Creating persistent Dev Tunnel '$TunnelName' on port $Port"
    
    # Delete old tunnel with same name if it exists (ignore errors)
    devtunnel delete $TunnelName 2>$null
    
    # Create new tunnel with anonymous access (required for Bot Framework)
    devtunnel create $TunnelName --allow-anonymous
    if ($LASTEXITCODE -ne 0) { Write-Err "Failed to create tunnel"; exit 1 }
    
    # Add port mapping
    devtunnel port create $TunnelName -p $Port --protocol http
    if ($LASTEXITCODE -ne 0) { Write-Err "Failed to add port $Port"; exit 1 }
    
    Write-OK "Tunnel '$TunnelName' created with port $Port"
} else {
    # Verify tunnel exists
    $tunnelCheck = devtunnel show $TunnelName 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Err "Tunnel '$TunnelName' not found. Run with -Setup flag first:"
        Write-Err "  .\devTools\Start-TeamsDev.ps1 -Setup"
        exit 1
    }
    Write-OK "Tunnel '$TunnelName' exists"
}

# ─── 2.  Start the tunnel in background ──────────────────────────────────
Write-Step "Starting Dev Tunnel"

# Kill any existing tunnel host process
Get-Process -Name "devtunnel" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1

# Start tunnel hosting in a new window so it stays alive
$tunnelProc = Start-Process -FilePath "devtunnel" `
    -ArgumentList "host", $TunnelName, "--allow-anonymous" `
    -PassThru -WindowStyle Normal

Start-Sleep -Seconds 3  # Give the tunnel time to initialize

# Get the tunnel URL by parsing "devtunnel show" text output.
# The output contains a line like "Tunnel ID : prism-parser-dev.use"
# The URL format is https://<name>-<port>.<cluster>.devtunnels.ms
$tunnelUrl = ""
$showLines = devtunnel show $TunnelName 2>&1 | Out-String

# Extract tunnel ID (format: "name.cluster")
if ($showLines -match 'Tunnel ID\s*:\s*(\S+)') {
    $fullId = $Matches[1]  # e.g. "prism-parser-dev.use"
    $parts = $fullId -split '\.'
    if ($parts.Count -ge 2) {
        $tName   = $parts[0]                            # prism-parser-dev
        $cluster = $parts[1..($parts.Count-1)] -join '.' # use
        $tunnelUrl = "https://${tName}-${Port}.${cluster}.devtunnels.ms"
    }
}

if (-not $tunnelUrl) {
    Write-Warn "Could not auto-detect tunnel URL."
    Write-Warn "Check the tunnel host window for the URL, or run:"
    Write-Warn "  devtunnel show $TunnelName"
    $tunnelUrl = "<CHECK_TUNNEL_WINDOW>"
} else {
    Write-OK "Tunnel URL: $tunnelUrl"
}

$messagingEndpoint = "$tunnelUrl/api/messages"

# Save tunnel URL for other scripts
@"
# Auto-generated by Start-TeamsDev.ps1 — $(Get-Date -Format "yyyy-MM-dd HH:mm:ss")
TUNNEL_URL=$tunnelUrl
MESSAGING_ENDPOINT=$messagingEndpoint
TUNNEL_NAME=$TunnelName
"@ | Set-Content -Path $EnvFile -Encoding UTF8

Write-OK "Saved tunnel info to $EnvFile"

# ─── 3.  Package the manifest ────────────────────────────────────────────
# Note: Packaging is delegated to build_teams_zip.py — a dedicated Python
# script that reads appManifest/manifest.json, re-serializes it as clean
# JSON (stripping any JSONC comments), bundles it with the icon PNGs, and
# writes a properly-structured ZIP using Python's zipfile module.
# Centralising this in one script avoids duplication and ensures the same
# ZIP format is produced whether you run Start-TeamsDev.ps1 or call
# build_teams_zip.py directly from the command line.
if (-not $NoPackage) {
    Write-Step "Packaging Teams app manifest"
    
    $buildScript = Join-Path $DevToolsDir "build_teams_zip.py"
    $zipPath     = Join-Path $DevToolsDir "build\PrismParser.zip"
    
    Push-Location $ProjectRoot
    try {
        & $VenvPython $buildScript
        if ($LASTEXITCODE -ne 0) {
            Write-Err "build_teams_zip.py failed (exit code $LASTEXITCODE)"
            exit 1
        }
    }
    finally {
        Pop-Location
    }
    
    # Read the manifest to display the Bot ID in output
    $manifestPath = Join-Path $ManifestDir "manifest.json"
    $manifestObj  = Get-Content $manifestPath -Raw | ConvertFrom-Json
    
    Write-OK "App package created: $zipPath"
    Write-OK "Manifest Bot ID: $($manifestObj.bots[0].botId)"
} else {
    Write-OK "Skipped manifest packaging (-NoPackage)"
}

# ─── 4.  Print next steps ────────────────────────────────────────────────
Write-Step "Teams Development Environment Ready"
Write-Host ""
Write-Host "  Tunnel URL:          $tunnelUrl" -ForegroundColor White
Write-Host "  Messaging Endpoint:  $messagingEndpoint" -ForegroundColor White
Write-Host "  Bot ID:              c357e3c1-0430-4d7a-83ee-e96f917ec2bf" -ForegroundColor White
Write-Host ""

Write-Host "  ┌─────────────────────────────────────────────────────────────┐" -ForegroundColor Yellow
Write-Host "  │  REQUIRED: Update your Azure Bot's messaging endpoint      │" -ForegroundColor Yellow
Write-Host "  │                                                             │" -ForegroundColor Yellow
Write-Host "  │  1. Go to Azure Portal > Bot Services > Configuration      │" -ForegroundColor Yellow
Write-Host "  │  2. Set Messaging endpoint to:                             │" -ForegroundColor Yellow
Write-Host "  │     $messagingEndpoint" -ForegroundColor Yellow -NoNewline
$padding = 60 - $messagingEndpoint.Length
if ($padding -gt 0) { Write-Host (" " * $padding) -NoNewline -ForegroundColor Yellow }
Write-Host "│" -ForegroundColor Yellow
Write-Host "  │  3. Click Apply                                            │" -ForegroundColor Yellow
Write-Host "  │                                                             │" -ForegroundColor Yellow
Write-Host "  │  THEN: Sideload the app in Teams                          │" -ForegroundColor Yellow
Write-Host "  │  1. Open Teams > Apps > Manage your apps                   │" -ForegroundColor Yellow
Write-Host "  │  2. Upload a custom app > Upload for me                    │" -ForegroundColor Yellow
Write-Host "  │  3. Select: devTools/build/PrismParser.zip                │" -ForegroundColor Yellow
Write-Host "  │  4. Click Add — start chatting with the bot!               │" -ForegroundColor Yellow
Write-Host "  └─────────────────────────────────────────────────────────────┘" -ForegroundColor Yellow
Write-Host ""

# ─── 5.  Optionally start the bot server ─────────────────────────────────
if (-not $SkipServer) {
    Write-Step "Starting Prism Parser bot server on port $Port"
    Write-Host "    Press Ctrl+C to stop the server and tunnel" -ForegroundColor DarkGray
    Write-Host ""
    
    Push-Location $ProjectRoot
    try {
        & $VenvPython app.py
    }
    finally {
        Pop-Location
        # Clean up tunnel when server stops
        Write-Step "Shutting down Dev Tunnel"
        if ($tunnelProc -and -not $tunnelProc.HasExited) {
            $tunnelProc | Stop-Process -Force -ErrorAction SilentlyContinue
        }
        Write-OK "Tunnel stopped"
    }
} else {
    Write-OK "Server not started (-SkipServer). Start manually with:"
    Write-Host "    cd $ProjectRoot" -ForegroundColor DarkGray
    Write-Host "    & $VenvPython app.py" -ForegroundColor DarkGray
    Write-Host ""
    Write-Host "    Press Enter to stop the tunnel when done..." -ForegroundColor DarkGray
    Read-Host
    if ($tunnelProc -and -not $tunnelProc.HasExited) {
        $tunnelProc | Stop-Process -Force -ErrorAction SilentlyContinue
    }
    Write-OK "Tunnel stopped"
}
