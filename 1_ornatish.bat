@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Kuy optom bazasi - o'rnatish
set "PY=python"
where py >nul 2>nul && set "PY=py -3"

if exist config.ini goto cfgbor
copy config.example.ini config.ini >nul
echo config.ini yaratildi. Uni Bloknotda ochib, PostgreSQL va sayt parollarini yozing, keyin bu faylni qayta oching.
notepad config.ini
pause
exit /b 0

:cfgbor
echo [1/3] Python kutubxonalari o'rnatilmoqda...
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto pyxato

for /f "usebackq delims=" %%p in (`%PY% -c "import db;print(db.cfg()['postgres']['password'])"`) do set "PGPASS=%%p"

echo [2/3] PostgreSQL tekshirilmoqda...
sc query state= all | findstr /I "postgresql" >nul
if not errorlevel 1 goto pgbor

echo PostgreSQL topilmadi - o'rnatilmoqda, 5-10 daqiqa. Ruxsat so'ralsa Da bosing...
winget install -e --id PostgreSQL.PostgreSQL.17 --accept-package-agreements --accept-source-agreements --override "--mode unattended --unattendedmodeui minimal --superpassword %PGPASS% --serverport 5432"
if errorlevel 1 goto pgxato
echo PostgreSQL ishga tushishi kutilmoqda...
timeout /t 15 /nobreak >nul
goto baza

:pgbor
echo PostgreSQL o'rnatilgan. Uning paroli config.ini dagi password bilan bir xil bo'lsin.

:baza
echo [3/3] Baza yaratilmoqda va eski Excel fayllar yuklanmoqda...
%PY% setup_db.py
echo.
echo Tayyor. Endi 2_ishga_tushir.bat ni oching.
pause
exit /b 0

:pyxato
echo Python topilmadi yoki kutubxonalarni o'rnatib bo'lmadi.
pause
exit /b 1

:pgxato
echo PostgreSQL ni winget bilan o'rnatib bo'lmadi. https://www.postgresql.org/download/windows/ dan qo'lda o'rnating,
echo superuser parolini config.ini dagi password bilan bir xil qiling, keyin bu faylni qayta oching.
pause
exit /b 1
