@echo off
title Contabilidad Prontoenvios
cd /d "%~dp0"
if not exist "%~dp0runtime\python\python.exe" (
  echo Primera vez: preparando el programa...
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1"
)
"%~dp0runtime\python\python.exe" "%~dp0run.py"
if errorlevel 1 pause
