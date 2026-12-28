@echo off
chcp 65001 >nul
set COUNT=%1
if "%COUNT%"=="" set COUNT=5
"%~dp0arena.exe" test --matches %COUNT% --timeout 10
pause

