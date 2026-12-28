@echo off
chcp 65001 >nul
title Арена Brood War — шоу
cd /d "%~dp0"

echo ==========================================
echo   ШОУ: боты воюют без остановки
echo   окна рядом, ускорение x3.5, бои сами
echo   остановить: Ctrl+Break или arena.exe stop
echo ==========================================
echo.

set SC_KEEP=1
arena.exe demo --ai-a ZergBot.dll --race-a Zerg --ai-b ProtossBot.dll --race-b Protoss
echo.
echo Дальше серия идёт сама. Это окно можно свернуть.
:wait
timeout /t 10 /nobreak >nul
goto wait
