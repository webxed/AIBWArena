@echo off
chcp 65001 >nul
set TIMEOUT=%1
if "%TIMEOUT%"=="" set TIMEOUT=10
"%~dp0arena.exe" referee --timeout %TIMEOUT%
pause

