@echo off
chcp 65001 >nul
title AIBWArena — установка
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install.ps1" %*
echo.
pause
