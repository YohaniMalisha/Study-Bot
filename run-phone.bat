@echo off
rem Study Bot for phone + PC: reachable from your Wi-Fi and Tailscale devices (password required).
rem For PC-only use, run run.bat instead. See docs\phone-access.md.
setlocal
cd /d "%~dp0"
title Study Bot (phone access)

where uv >nul 2>nul
if errorlevel 1 (
    echo uv is not installed. Run run.bat once first.
    pause
    exit /b 1
)
uv sync --quiet
if errorlevel 1 (
    echo Dependency install failed. See the messages above.
    pause
    exit /b 1
)

rem Refuse to open the app to the network without a password.
uv run python -c "import sys; from study_bot.config import get_settings; sys.exit(0 if get_settings().app_password.get_secret_value() else 1)"
if errorlevel 1 (
    echo.
    echo APP_PASSWORD is not set in .env.
    echo Phone access makes the app reachable from other devices, so a password is required.
    echo Open .env, set APP_PASSWORD=your-password, save, and run this again.
    echo.
    pause
    exit /b 1
)

echo.
echo Study Bot is starting. Open one of these on your phone:
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -match 'Wi-Fi|Wireless|WLAN|Ethernet' -and $_.IPAddress -notlike '169.254*' } | ForEach-Object { $_.IPAddress }"`) do echo     Same Wi-Fi:  http://%%i:8501
where tailscale >nul 2>nul
if not errorlevel 1 (
    for /f "usebackq delims=" %%i in (`tailscale ip -4 2^>nul`) do echo     Tailscale:   http://%%i:8501
)
echo On this PC: http://localhost:8501
echo If Windows Firewall asks, allow access on PRIVATE networks only.
echo Close this window or press Ctrl+C to stop.
echo.
uv run streamlit run src\study_bot\ui\app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true --browser.gatherUsageStats false

pause
