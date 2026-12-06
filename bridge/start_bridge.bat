@echo off
REM AI Engineering Office - desktop bridge for AutoCAD and Revit
cd /d "%~dp0"
if not exist office_bridge.ini (
  copy office_bridge.ini.example office_bridge.ini >nul
  echo Created office_bridge.ini - open it, paste your bridge key, then run this file again.
  notepad office_bridge.ini
  exit /b
)
py -m pip install --quiet -r requirements.txt
py office_bridge.py
pause
