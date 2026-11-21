@echo off
setlocal
title Stop TRIMURTI Central Brain
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop.ps1"
endlocal
