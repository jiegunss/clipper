@echo off
cd /d "%~dp0"
title Clipper
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
  echo Clipper belum diinstal. Jalankan INSTAL.bat dulu.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" app\clipper.py
if errorlevel 1 pause
