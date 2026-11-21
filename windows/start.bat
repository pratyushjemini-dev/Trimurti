@echo off
setlocal
title TRIMURTI Central Brain
echo Starting TRIMURTI Windows Central Brain...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Server stopped with error code %ERRORLEVEL%.
    pause
)
endlocal
