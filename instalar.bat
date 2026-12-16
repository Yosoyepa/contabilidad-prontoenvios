@echo off
rem Prepara el programa (solo la primera vez o al actualizar librerias)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1"
pause
