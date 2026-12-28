@echo off
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\quickstart.ps1" -QuickPlay
if errorlevel 1 pause
