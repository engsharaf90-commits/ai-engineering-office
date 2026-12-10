@echo off
setlocal
cd /d "%~dp0"
title Connect the AI team to your Claude plan
if not exist ".env" (
  echo Run START.bat first.
  pause
  exit /b 1
)
echo.
echo  1^) A sign-in link will appear below. Open it, sign in with your Claude account and approve.
echo  2^) Copy the long token that appears ^(it starts with sk-ant-^).
echo.
docker compose run --rm worker python -m app.cli claude-token
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\save-token.ps1"
if errorlevel 1 ( pause & exit /b 1 )
docker compose up -d
echo.
echo  Done. The AI team is connected. Open http://localhost:3000
pause
