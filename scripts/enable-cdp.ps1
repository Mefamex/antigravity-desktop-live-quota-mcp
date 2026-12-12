# Patches Antigravity Desktop Windows shortcuts (.lnk) with --remote-debugging-port=0
# so Chrome DevTools Protocol (CDP) is enabled for Live Quota Bar injection.

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

function Join-OptionalPath([string]$base, [string]$child) {
    if ([string]::IsNullOrWhiteSpace($base)) { return $null }
    if ([string]::IsNullOrEmpty($child)) { return $base }
    return (Join-Path $base $child)
}

$wsh = New-Object -ComObject WScript.Shell
$desktopDir = [Environment]::GetFolderPath('Desktop')
$commonDesktopDir = [Environment]::GetFolderPath('CommonDesktopDirectory')
$startMenuPrograms = Join-OptionalPath ([Environment]::GetFolderPath('StartMenu')) 'Programs'
$commonStartMenuPrograms = Join-OptionalPath ([Environment]::GetFolderPath('CommonStartMenu')) 'Programs'
$taskBarDir = Join-OptionalPath ([Environment]::GetFolderPath('ApplicationData')) 'Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar'

$searchDirs = @(
    $desktopDir,
    $commonDesktopDir,
    $startMenuPrograms,
    $commonStartMenuPrograms,
    $taskBarDir
) | Where-Object { $_ -and (Test-Path $_) }

$commonDirs = @(
    $commonDesktopDir,
    $commonStartMenuPrograms
) | Where-Object { $_ } | ForEach-Object { $_.TrimEnd('\') + '\' }

$patched = @()
$already = @()
$errors = @()
$userErrors = @()

$shortcuts = @()
foreach ($dir in $searchDirs) {
    $shortcuts += Get-ChildItem -Path $dir -Filter '*Antigravity*.lnk' -Recurse -ErrorAction SilentlyContinue
}

foreach ($item in ($shortcuts | Sort-Object -Property FullName -Unique)) {
    try {
        $sc = $wsh.CreateShortcut($item.FullName)
        $target = [string]$sc.TargetPath
        $exeName = if ($target) { [System.IO.Path]::GetFileName($target) } else { '' }
        if ($target -notmatch 'antigravity' -or $target -match 'antigravity-ide' -or $exeName -match '^unins') {
            continue
        }
        $scArgs = [string]$sc.Arguments
        if ($scArgs -match '--remote-debugging-port') {
            $already += $item.FullName
            continue
        }
        $sc.Arguments = ("--remote-debugging-port=0 " + $scArgs).Trim()
        $sc.Save()
        $patched += $item.FullName
    } catch {
        $msg = "$($item.FullName): $($_.Exception.Message)"
        $errors += $msg
        $isCommon = $false
        foreach ($cd in $commonDirs) {
            if ($item.FullName.StartsWith($cd, [System.StringComparison]::OrdinalIgnoreCase)) {
                $isCommon = $true
                break
            }
        }
        if (-not $isCommon) {
            $userErrors += $msg
        }
    }
}

$result = [ordered]@{
    ok = ($patched.Count -gt 0 -or $already.Count -gt 0) -and ($userErrors.Count -eq 0)
    patched = $patched
    already_enabled = $already
    errors = $errors
}
$result | ConvertTo-Json -Compress
