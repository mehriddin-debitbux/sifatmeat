@echo off
chcp 65001 >nul
net session >nul 2>&1
if errorlevel 1 (
  echo Administrator huquqi so'ralmoqda - chiqqan oynada "Да" ni bosing...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
title Sifat Meat - sayt va botni serverga ko'chirish
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\serverga.ps1" -Rejim kochirish
echo.
pause
