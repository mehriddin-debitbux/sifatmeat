@echo off
chcp 65001 >nul
title Sifat Meat - sayt to'g'ridan-to'g'ri serverdan (HTTPS)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\serverga.ps1" -Rejim https
echo.
pause
