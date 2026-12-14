@echo off
chcp 65001 >nul
if exist "%~dp0SERVERDA.txt" (
  type "%~dp0SERVERDA.txt"
  echo.
  pause
  exit /b
)

cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
set "VBS=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\kuy_baza_server.vbs"
> "%VBS%" echo Set sh = CreateObject("WScript.Shell")
>> "%VBS%" echo sh.CurrentDirectory = "%~dp0"
>> "%VBS%" echo sh.Run "cmd /c %PY% server.py", 7, False
echo Kompyuter yoqilganda baza sayti o'zi ishga tushadi.
start "" wscript "%VBS%"
pause
