@echo off
cd /d "%~dp0"
echo Stopping the AI Engineering Office (your data is kept)...
docker compose stop
pause
