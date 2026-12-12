@echo off
setlocal
set "REPO_DIR=%~dp0.."
for %%I in ("%REPO_DIR%") do set "REPO_DIR=%%~fI"
set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "VBS_PATH=%STARTUP_DIR%\antigravity-live-quota-mcp.vbs"

set "PYTHONW_EXE="
if defined PYTHONW_PATH (
    if exist "%PYTHONW_PATH%" set "PYTHONW_EXE=%PYTHONW_PATH%"
)
if not defined PYTHONW_EXE (
    for /f "delims=" %%P in ('where pythonw.exe 2^>nul') do (
        if not defined PYTHONW_EXE (
            echo "%%P" | find /i "WindowsApps" >nul
            if errorlevel 1 set "PYTHONW_EXE=%%P"
        )
    )
)
if not defined PYTHONW_EXE (
    echo [ERROR] Could not locate a real pythonw.exe on PATH (skipping WindowsApps stub).
    echo Set PYTHONW_PATH to your Python installation's pythonw.exe and retry.
    exit /b 1
)

if not exist "%STARTUP_DIR%" mkdir "%STARTUP_DIR%"

> "%VBS_PATH%" echo Set WshShell = CreateObject("WScript.Shell"^)
>> "%VBS_PATH%" echo WshShell.Run """%PYTHONW_EXE%"" -B ""%REPO_DIR%\main.py"" --watch-only", 0, False

echo [SUCCESS] Created silent startup launcher: "%VBS_PATH%"
echo Python launcher: "%PYTHONW_EXE%"
echo Antigravity Live Quota watcher will now start silently on Windows login.
endlocal
