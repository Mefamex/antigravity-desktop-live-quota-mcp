# Removes --remote-debugging-port from Antigravity Desktop Windows shortcuts (.lnk)
# so Chrome DevTools Protocol (CDP) is disabled again while MCP tools keep working.

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

$wsh = New-Object -ComObject WScript.Shell
$searchDirs = @(
    [Environment]::GetFolderPath('Desktop'),
    (Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) ''),
    (Join-Path ([Environment]::GetFolderPath('StartMenu')) 'Programs'),
    (Join-Path ([Environment]::GetFolderPath('CommonStartMenu')) 'Programs'),
    (Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar')
) | Where-Object { $_ -and (Test-Path $_) }

$commonDirs = @(
    (Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) ''),
    (Join-Path ([Environment]::GetFolderPath('CommonStartMenu')) 'Programs')
) | Where-Object { $_ }

$cleaned = @()
$unchanged = @()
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
        if ($target -notmatch 'antigravity' -or $target -match 'antigravity-ide') {
            continue
        }
        $scArgs = [string]$sc.Arguments
        if ($scArgs -notmatch '--remote-debugging-port') {
            $unchanged += $item.FullName
            continue
        }
        $newArgs = [regex]::Replace($scArgs, '(^|\s)--remote-debugging-port(?:=\S+|\s+\d+)?', ' ').Trim()
        $newArgs = [regex]::Replace($newArgs, '\s{2,}', ' ')
        $sc.Arguments = $newArgs
        $sc.Save()
        $cleaned += $item.FullName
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
    ok = ($userErrors.Count -eq 0) -and (($cleaned.Count -gt 0 -or $unchanged.Count -gt 0) -or ($errors.Count -eq 0))
    cleaned = $cleaned
    unchanged = $unchanged
    errors = $errors
}
$result | ConvertTo-Json -Compress
