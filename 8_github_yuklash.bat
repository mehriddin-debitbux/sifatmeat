@echo off
chcp 65001 >nul
cd /d "%~dp0"
title GitHub'ga yuklash - sifatmeat

set "GIT=git"
if exist "%ProgramFiles%\Git\cmd\git.exe" set "GIT=%ProgramFiles%\Git\cmd\git.exe"
set "REPO=git@github.com:mehriddin-debitbux/sifatmeat.git"

if exist .git goto init_bor
"%GIT%" init -b main
if errorlevel 1 goto xato
:init_bor
"%GIT%" config user.name "mehriddin-debitbux"
"%GIT%" config user.email "mehriddin-debitbux@users.noreply.github.com"
"%GIT%" remote remove origin >nul 2>&1
"%GIT%" remote add origin %REPO%

rem Telegram bot kodi: asl papka ..\kuy_bot, bu yerga faqat kod nusxalanadi (token, klientlar ma'lumoti va jurnalsiz)
if exist "%~dp0..\kuy_bot\bot.py" (
  if exist "%~dp0kuy_bot" rmdir /s /q "%~dp0kuy_bot"
  robocopy "%~dp0..\kuy_bot" "%~dp0kuy_bot" *.py *.bat *.txt *.ttf *.jpg /S /XD __pycache__ "%~dp0..\kuy_bot\kuy_bot" /XF config.ini baza.json bot_log.txt izohlar.csv *_eski* /NFL /NDL /NJH /NJS /NP >nul
)

"%GIT%" add -A
rem Xavfsizlik: parollar, bot tokeni va klientlar ma'lumoti hech qachon yuklanmasin
"%GIT%" rm --cached --ignore-unmatch -q config.ini kuy_bot/config.ini kuy_bot/baza.json kuy_bot/izohlar.csv kuy_bot/bot_log.txt >nul 2>&1
"%GIT%" ls-files --cached | findstr /I /R "config\.ini$ baza\.json$ izohlar\.csv$ bot_log\.txt$" >nul
if not errorlevel 1 goto parol

"%GIT%" status --short
echo.
"%GIT%" diff --cached --quiet
if not errorlevel 1 goto push
if exist commit_xabar.txt (
  "%GIT%" commit -F commit_xabar.txt
) else (
  "%GIT%" commit -m "Sifat Meat ERP: kuy optom klientlar hisobi" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" -m "Claude-Session: https://claude.ai/code/session_017W9p2MEwYRG1FBCHtjQWZ1"
)
if errorlevel 1 goto xato
if exist commit_xabar.txt del commit_xabar.txt

:push
"%GIT%" branch -M main
"%GIT%" push -u origin main
if errorlevel 1 goto xato
echo.
echo Tayyor! Loyiha GitHub'ga yuklandi: https://github.com/mehriddin-debitbux/sifatmeat
pause
exit /b 0

:parol
echo XAVF: maxfiy fayl (config.ini / baza.json) yuklanishga tayyorlanib qoldi - to'xtatildi. Hech narsa yuborilmadi.
pause
exit /b 1
:xato
echo Xato chiqdi. Oynaning rasmini yuboring.
pause
exit /b 1
