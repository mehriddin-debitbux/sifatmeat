@echo off
chcp 65001 >nul
title Sifat Meat - tunnelni serverga ulash
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\serverga.ps1" -Rejim tunnel
echo.
pause
