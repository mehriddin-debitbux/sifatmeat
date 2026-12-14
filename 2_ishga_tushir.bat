@echo off
chcp 65001 >nul
if exist "%~dp0SERVERDA.txt" (
  type "%~dp0SERVERDA.txt"
  echo.
  pause
  exit /b
)

title KUY OPTOM BAZA - SAYT (localhost:5000)
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
rem Eski nusxa (oyna yoki avtomatik ishga tushgan) ishlab tursa - to'xtatamiz, aks holda eski kod ishlab qoladi
for /f "usebackq delims=" %%p in (`%PY% -c "import db;print(db.cfg().getint('web','port',fallback=5000))"`) do set "PORT=%%p"
if not defined PORT set "PORT=5000"
powershell -NoProfile -Command "$ids = Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique; foreach ($i in $ids) { if ($i -gt 4) { Stop-Process -Id $i -Force -ErrorAction SilentlyContinue; Write-Host ('Eski sayt to''xtatildi (PID ' + $i + ')') } }; Start-Sleep -Milliseconds 800"
%PY% server.py --brauzer
pause
