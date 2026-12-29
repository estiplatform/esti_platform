@echo off
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js is not installed. Get the LTS version from https://nodejs.org and run this file again.
  pause
  exit /b 1
)
if not exist node_modules call npm install
if errorlevel 1 (
  pause
  exit /b 1
)
start "" cmd /c "timeout /t 8 >nul & start http://localhost:4310"
call npm start
pause
