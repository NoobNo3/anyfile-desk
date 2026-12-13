@echo off
title AnyFile Desk - Enable Free AutoPilot
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\enable_autopilot.ps1"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Setup encountered an error. Review the message above.
)
echo.
pause
