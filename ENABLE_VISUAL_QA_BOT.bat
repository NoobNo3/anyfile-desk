@echo off
title AnyFile Desk - Enable Free AI Visual Tester & Auto-Fixer Bot
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\enable_visual_qa_bot.ps1"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Setup encountered an error. Review the message above.
)
echo.
pause
