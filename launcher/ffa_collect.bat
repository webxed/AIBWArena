@echo off
chcp 65001 >nul
title AIBWArena — рубилово + статистика
cd /d "%~dp0"

rem Гоняет N рубилов и снимает статистику каждого бота после матча.
rem   ffa_collect.bat 3

if "%SC_GAME_DIR%"=="" set SC_GAME_DIR=C:\Program Files (x86)\Starcraft
set RES=%SC_GAME_DIR%\bwapi-data\results
set OUT=%~dp0matches\ffa-stats
set COUNT=%1
if "%COUNT%"=="" set COUNT=3

if not exist "%OUT%" mkdir "%OUT%"

for /L %%i in (1,1,%COUNT%) do (
  echo === матч %%i из %COUNT% ===
  arena.exe ffa --windows 0 --timeout 8
  if not exist "%OUT%\match-%%i" mkdir "%OUT%\match-%%i"
  copy /y "%RES%\status_*.txt" "%OUT%\match-%%i\" >nul 2>&1
  copy /y "%RES%\result_*.txt" "%OUT%\match-%%i\" >nul 2>&1
  echo   статистика снята в %OUT%\match-%%i
)

echo.
echo готово: %OUT%
pause
