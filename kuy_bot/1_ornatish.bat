@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Kerakli dasturlar o'rnatilmoqda...
py -m pip install -r talablar.txt
if errorlevel 1 python -m pip install -r talablar.txt
echo.
echo Tayyor. Endi config.ini ni to'ldirib, ishga_tushir.bat ni bosing.
pause
