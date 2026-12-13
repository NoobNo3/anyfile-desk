@echo off
title AnyFile Desk - Build Setup Installer
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\build_all.ps1"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Build encountered an error. Review the message above.
)
echo.
pause
