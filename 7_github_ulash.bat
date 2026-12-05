@echo off
chcp 65001 >nul
cd /d "%~dp0"
title GitHub - SSH kalit bilan ulash

echo [1/4] Git tekshirilmoqda...
set "GIT=git"
if exist "%ProgramFiles%\Git\cmd\git.exe" set "GIT=%ProgramFiles%\Git\cmd\git.exe"
"%GIT%" --version >nul 2>&1
if not errorlevel 1 goto gitbor
echo Git o'rnatilmoqda...
winget install -e --id Git.Git --accept-package-agreements --accept-source-agreements
set "GIT=%ProgramFiles%\Git\cmd\git.exe"
"%GIT%" --version >nul 2>&1
if errorlevel 1 goto gitxato
:gitbor
"%GIT%" --version

set "SSHK=ssh-keygen"
set "SSH=ssh"
if exist "%ProgramFiles%\Git\usr\bin\ssh-keygen.exe" set "SSHK=%ProgramFiles%\Git\usr\bin\ssh-keygen.exe"
if exist "%ProgramFiles%\Git\usr\bin\ssh.exe" set "SSH=%ProgramFiles%\Git\usr\bin\ssh.exe"

echo [2/4] SSH kalit...
if not exist "%USERPROFILE%\.ssh" mkdir "%USERPROFILE%\.ssh"
if exist "%USERPROFILE%\.ssh\id_ed25519.pub" goto kalitbor
"%SSHK%" -t ed25519 -C "sifatmeat-pc" -f "%USERPROFILE%\.ssh\id_ed25519" -N ""
if errorlevel 1 goto kalitxato
:kalitbor
echo.
echo ===== OCHIQ KALIT (public key) =====
type "%USERPROFILE%\.ssh\id_ed25519.pub"
echo ====================================
clip < "%USERPROFILE%\.ssh\id_ed25519.pub"
echo.
echo [3/4] Kalit buferga nusxalandi. Brauzerda GitHub sahifasi ochiladi:
echo   Title: sifatmeat-pc,  Key: Ctrl+V,  keyin [Add SSH key] tugmasini bosing.
start "" https://github.com/settings/ssh/new
echo.
echo Kalitni GitHub'ga qo'shgach, shu oynada istalgan tugmani bosing...
pause >nul

echo [4/4] GitHub bilan ulanish tekshirilmoqda...
"%SSH%" -T -o StrictHostKeyChecking=accept-new git@github.com 2>&1 | findstr /I "successfully authenticated"
if errorlevel 1 goto ulanmadi
echo.
echo Tayyor! Kompyuter GitHub'ga SSH orqali ulandi. Endi 8_github_yuklash.bat ni oching.
pause
exit /b 0

:ulanmadi
echo GitHub kalitni qabul qilmadi. Kalit GitHub'ga to'liq qo'shilganini tekshirib, bu faylni qayta oching.
pause
exit /b 1
:gitxato
echo Git o'rnatilmadi. https://git-scm.com/download/win dan o'rnating va qayta oching.
pause
exit /b 1
:kalitxato
echo SSH kalit yaratib bo'lmadi.
pause
exit /b 1
