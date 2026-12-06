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

"%GIT%" add -A
rem Xavfsizlik: config.ini (parollar) hech qachon yuklanmasin
"%GIT%" rm --cached config.ini >nul 2>&1
"%GIT%" ls-files --cached config.ini | findstr /I "config.ini" >nul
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
echo XAVF: config.ini yuklanishga tayyorlanib qoldi - to'xtatildi. Hech narsa yuborilmadi.
pause
exit /b 1
:xato
echo Xato chiqdi. Oynaning rasmini yuboring.
pause
exit /b 1
