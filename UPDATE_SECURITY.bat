@echo off
title AnyFile Desk - Install Free Antivirus & Security Shield
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\update_security.ps1"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Security update encountered an error. Review the message above.
)
echo.
pause
