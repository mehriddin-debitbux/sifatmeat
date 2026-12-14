@echo off
chcp 65001 >nul
if exist "%~dp0..\kuy_baza\SERVERDA.txt" (
  type "%~dp0..\kuy_baza\SERVERDA.txt"
  echo.
  pause
  exit /b
)

set "S=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
(
echo @echo off
echo timeout /t 20 ^>nul
echo start "Kuy bot" /min "%~dp02_ishga_tushir.bat"
) > "%S%\kuy_bot_avto.bat"
if exist "%S%\kuy_bot_avto.bat" (echo Tayyor! Kompyuter yoqilganda bot o'zi ishga tushadi.) else (echo XATO: avtoyoqish fayli yozilmadi.)
echo Bot hozir ishga tushyapti...
start "Kuy bot" /min "%~dp02_ishga_tushir.bat"
timeout /t 5 >nul
