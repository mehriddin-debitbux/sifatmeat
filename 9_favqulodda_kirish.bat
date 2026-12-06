@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Favqulodda kirish
py -3 favqulodda_kirish.py
echo.
pause
