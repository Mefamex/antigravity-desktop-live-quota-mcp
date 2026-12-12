# One-command Windows installer for antigravity-desktop-live-quota-mcp.
# Registers the MCP server in %USERPROFILE%\.gemini\config\mcp_config.json,
# optionally enables CDP on Antigravity Desktop shortcuts, and triggers a badge check.

param(
    [switch]$SkipCdp,
    [switch]$WithStartup
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

$repoDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$mainPy = Join-Path $repoDir "main.py"

$pythonExe = $null
foreach ($cmd in @("python", "python3")) {
    $found = Get-Command $cmd -ErrorAction SilentlyContinue
    if ($found -and $found.Source -notmatch 'WindowsApps') {
        $pythonExe = $found.Source
        break
    }
}
if (-not $pythonExe) {
    Write-Error "Python 3 was not found on PATH (excluding WindowsApps stub). Install Python 3.10+ first."
    exit 1
}

$cliArgs = @("-B", $mainPy, "--install-windows")
if ($SkipCdp) { $cliArgs += "--skip-cdp" }
if ($WithStartup) { $cliArgs += "--with-startup" }

& $pythonExe @cliArgs
$rc = $LASTEXITCODE
if ($rc -ne 0) {
    exit $rc
}

# Best-effort immediate badge injection if Antigravity Desktop is already running with CDP
& $pythonExe -B $mainPy --inject | Out-Null
exit 0
