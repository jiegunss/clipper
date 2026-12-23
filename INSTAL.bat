@echo off
setlocal
cd /d "%~dp0"
title Instal Clipper
set PYTHONUTF8=1
echo Menyiapkan Clipper. Butuh internet dan ruang sekitar 5 GB.
echo.
set "PY="
for %%V in (3.13 3.12) do (
  if not defined PY (
    py -%%V -c "import tkinter" >nul 2>nul && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys,tkinter; sys.exit(not (3,12)<=sys.version_info[:2]<=(3,13))" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo Python 3.12 atau 3.13 belum ada di laptop ini.
  echo Pasang Python 3.13 dulu dengan perintah ini di Command Prompt:
  echo.
  echo     winget install Python.Python.3.13
  echo.
  echo Setelah selesai, jalankan INSTAL.bat lagi.
  pause
  exit /b 1
)
echo Memakai: %PY%
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
if errorlevel 1 goto gagal
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r app\kebutuhan.txt
if errorlevel 1 goto gagal
where nvidia-smi >nul 2>nul
if errorlevel 1 (
  echo GPU NVIDIA tidak terdeteksi, transkrip akan memakai CPU.
) else (
  ".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r app\kebutuhan-gpu.txt
  if errorlevel 1 goto gagal
)
".venv\Scripts\python.exe" app\cek.py
if errorlevel 1 goto gagal
echo.
echo Selesai. Sekarang buka lewat BUKA CLIPPER.bat
pause
exit /b 0
:gagal
echo.
echo Instalasi berhenti karena ada masalah. Foto atau salin pesan di atas, lalu kirim ke yang memberimu aplikasi ini.
pause
exit /b 1
