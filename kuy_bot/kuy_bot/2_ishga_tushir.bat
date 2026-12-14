@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
:qayta
py bot.py
if errorlevel 9009 python bot.py
echo Bot to'xtadi. 10 soniyadan keyin qayta ishga tushadi...
timeout /t 10 >nul
goto qayta
