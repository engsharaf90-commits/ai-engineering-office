@echo off
setlocal
cd /d "%~dp0"
title AI Engineering Office
echo.
echo  ==========  AI ENGINEERING OFFICE  ==========
echo.
where docker >nul 2>nul
if errorlevel 1 (
  echo  Docker Desktop is not installed. Install it first ^(free^), restart the PC, then run START.bat again.
  start "" "https://www.docker.com/products/docker-desktop/"
  pause
  exit /b 1
)
docker info >nul 2>nul
if not errorlevel 1 goto dockerready
echo  Starting Docker Desktop, please wait...
if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
set /a tries=0
:waitdocker
timeout /t 5 /nobreak >nul
docker info >nul 2>nul
if not errorlevel 1 goto dockerready
set /a tries+=1
if %tries% lss 60 goto waitdocker
echo  Docker Desktop did not start. Open it yourself, wait until it says "running", then run START.bat again.
pause
exit /b 1
:dockerready
if not exist ".env" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\first-setup.ps1"
  if errorlevel 1 ( pause & exit /b 1 )
)
echo  Building and starting the office. The FIRST time takes 10-20 minutes; later starts take seconds.
docker compose up -d --build
if errorlevel 1 (
  echo.
  echo  Something went wrong. Take a screenshot of this window and send it.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\wait-and-open.ps1"
echo.
echo  The office is running. Dashboard: http://localhost:3000
echo  You can close this window. To stop the office run STOP.bat
pause
