@echo off
chcp 65001 >nul
title Kuy optom ERP - internetga ulash (Cloudflare Tunnel)
net session >nul 2>&1
if errorlevel 1 goto admin

echo [1/2] cloudflared o'rnatilmoqda...
where cloudflared >nul 2>&1
if not errorlevel 1 goto bor
winget install -e --id Cloudflare.cloudflared --accept-package-agreements --accept-source-agreements
:bor
set "CF=cloudflared"
if exist "%ProgramFiles(x86)%\cloudflared\cloudflared.exe" set "CF=%ProgramFiles(x86)%\cloudflared\cloudflared.exe"
if exist "%ProgramFiles%\cloudflared\cloudflared.exe" set "CF=%ProgramFiles%\cloudflared\cloudflared.exe"

echo.
echo [2/2] Cloudflare saytida tunnel yaratganda berilgan TOKEN ni shu yerga qo'ying
echo (oynaga sichqonchaning o'ng tugmasini bossangiz qo'yiladi), keyin Enter bosing:
set /p "TOKEN=> "
if "%TOKEN%"=="" goto yoq
rem Butun buyruq qo'yilgan bo'lsa ham, faqat oxirgi so'z (token) olinadi
for %%w in (%TOKEN%) do set "T=%%w"
echo Token: %T:~0,12%...
if not "%T:~0,3%"=="eyJ" goto notoken
echo Eski cloudflared xizmati tozalanmoqda...
"%CF%" service uninstall >nul 2>&1
sc stop Cloudflared >nul 2>&1
sc delete Cloudflared >nul 2>&1
timeout /t 3 /nobreak >nul
"%CF%" service install %T%
if errorlevel 1 goto xato
echo.
echo Tayyor! Tunnel Windows xizmati sifatida o'rnatildi va kompyuter yoqilganda o'zi ishlaydi.
echo ERP sayti ham ishlab turishi kerak: SAYT_kuy_baza.bat yoki 3_avto_yoqish.bat
pause
exit /b 0

:admin
echo Bu faylni ADMINISTRATOR sifatida oching: faylga o'ng tugma - Запуск от имени администратора
pause
exit /b 1

:yoq
echo Token kiritilmadi.
pause
exit /b 1

:notoken
echo Bu token emas (tunnel ID bo'lishi mumkin). Token uzun bo'ladi va eyJ bilan boshlanadi.
echo Cloudflare: Tunnels - tunnelingiz - Configure - Windows - buyruqni to'liq nusxalang.
pause
exit /b 1

:xato
echo Xato chiqdi. Token to'g'ri nusxalanganini tekshiring yoki oynaning rasmini yuboring.
pause
exit /b 1
