<#
.SYNOPSIS
  Opens the dashboard with the results already in the database. PowerFactory is not needed and nothing is calculated.

.DESCRIPTION
  Starts the local server in the background (or reuses the one that already serves this database) and opens the
  browser. The server keeps running after this window closes; stop it with scripts\stop-dashboard.cmd.
  Needs the set-up installation: run scripts\setup.cmd once, or the PowerFactory script.

.PARAMETER Database   Results database (default: from outage-assessment.config.json, else backend\data)
.PARAMETER Port       Dashboard port (default: from the configuration, else 8765)
.PARAMETER NoBrowser  Start the server without opening the browser

.EXAMPLE
  .\scripts\start-dashboard.ps1
.EXAMPLE
  .\scripts\start-dashboard.ps1 -Database D:\Results\outages.sqlite3
#>
[CmdletBinding()]
param(
  [string]$Database,
  [int]$Port,
  [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) {
  Write-Host 'The dashboard is not set up yet. Run scripts\setup.cmd once, then start this again.' -ForegroundColor Yellow
  exit 1
}

$arguments = @((Join-Path $PSScriptRoot 'dashboard_launcher.py'))
if ($Database) { $arguments += @('--db', $Database) }
if ($Port) { $arguments += @('--port', "$Port") }
if ($NoBrowser) { $arguments += '--no-browser' }
& $Python @arguments
exit $LASTEXITCODE
