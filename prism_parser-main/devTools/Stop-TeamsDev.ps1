<#
.SYNOPSIS
    Stops the Teams local development environment.

.DESCRIPTION
    Cleans up the Dev Tunnel host process and optionally deletes the tunnel.
    Use -Delete to remove the persistent tunnel entirely.
#>

[CmdletBinding()]
param(
    [switch]$Delete  # Also delete the tunnel (not just stop hosting)
)

$TunnelName = "prism-parser-dev"

Write-Host "`n==> Stopping Teams development environment" -ForegroundColor Cyan

# Stop tunnel host process
$procs = Get-Process -Name "devtunnel" -ErrorAction SilentlyContinue
if ($procs) {
    $procs | Stop-Process -Force -ErrorAction SilentlyContinue
    Write-Host "    [OK] Stopped Dev Tunnel host process" -ForegroundColor Green
} else {
    Write-Host "    [OK] No tunnel host process running" -ForegroundColor Green
}

if ($Delete) {
    Write-Host "`n==> Deleting tunnel '$TunnelName'" -ForegroundColor Cyan
    devtunnel delete $TunnelName 2>$null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "    [OK] Tunnel deleted" -ForegroundColor Green
    } else {
        Write-Host "    [!] Tunnel not found or already deleted" -ForegroundColor Yellow
    }
}

# Reminder
Write-Host "`n==> Remember to update your Azure Bot's messaging endpoint" -ForegroundColor Yellow
Write-Host "    back to the production URL if you changed it." -ForegroundColor Yellow
Write-Host ""
