@echo off
chcp 65001 >nul
title KUY OPTOM BAZA - SAYT (localhost:5000)
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% server.py --brauzer
pause
