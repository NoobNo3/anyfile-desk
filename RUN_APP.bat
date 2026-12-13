@echo off
title AnyFile Desk - Quick Run
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_dev.ps1"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Launch encountered an error. Review the message above.
    pause
)
