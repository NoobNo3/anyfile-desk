@echo off
title AnyFile Desk - Publish to GitHub
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\publish_to_github.ps1"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Publish encountered an error. Review the message above.
)
echo.
pause
