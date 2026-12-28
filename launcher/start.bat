@echo off
chcp 65001 >nul
title AIBWArena
cd /d "%~dp0"
if exist "%~dp0tools\bwheadless\bwheadless.exe" set SC_BWHEADLESS=%~dp0tools\bwheadless\bwheadless.exe
if exist "%~dp0tools\Chaoslauncher\Chaoslauncher - MultiInstance.exe" set SC_LAUNCHER=%~dp0tools\Chaoslauncher\Chaoslauncher - MultiInstance.exe
if exist "%~dp0tools\ffmpeg\ffmpeg.exe" set "PATH=%~dp0tools\ffmpeg;%PATH%"
reg add "HKCU\Software\Chaoslauncher\PluginsEnabled" /v "BWAPI 4.4.0 Injector [RELEASE]" /t REG_SZ /d 1 /f >nul 2>&1
reg add "HKCU\Software\Chaoslauncher\PluginsEnabled" /v "W-MODE 1.02" /t REG_SZ /d 1 /f >nul 2>&1
if exist "%~dp0game_dir.txt" set /p SC_GAME_DIR=<"%~dp0game_dir.txt"
if exist "%~dp0game\StarCraft.exe" set SC_GAME_DIR=%~dp0game
if "%SC_GAME_DIR%"=="" set SC_GAME_DIR=C:\Program Files (x86)\Starcraft
reg add "HKCU\Software\Blizzard Entertainment\Starcraft" /v InstallPath /t REG_SZ /d "%SC_GAME_DIR%" /f >nul 2>&1
:menu
cls
echo ============================
echo        AIBWArena
echo ============================
echo.
echo   1 - играть самому против бота
echo   2 - бой двух ботов (ArenaBot против RushBot)
echo   3 - мой бот (DLL) против ArenaBot
echo   4 - мой ИИ (через мост)
echo   5 - остановить всё
echo   6 - бой двух ботов в окнах (демо)
 echo   7 - шоу: бои без остановки
echo   8 - Battle.net: настроить шлюз (данные из GitHub)
echo   9 - AIBWArena TUI (установка, обновление, характеры ботов)
echo   0 - выход
echo.
set /p choice=Выбор: 
if "%choice%"=="1" goto play
if "%choice%"=="2" goto bots
if "%choice%"=="3" goto mybot
if "%choice%"=="4" goto ai
if "%choice%"=="5" goto stopall
if "%choice%"=="6" goto demo
 if "%choice%"=="7" goto show
if "%choice%"=="8" goto bnetcfg
if "%choice%"=="9" goto tui
if "%choice%"=="0" exit /b
goto menu

:play
echo Кого ставим соперником?
echo.
echo   1 - слабый: он почти не играет, ты победишь
echo   2 - обычный: зерг, но щадящий - шанс есть
echo   3 - сильный: терран-бот, тебя вынесут
echo   0 - назад
echo.
set /p level=Выбор: 
if "%level%"=="0" goto menu
set "OPP=IdleBot.dll"
set "RACE=Terran"
if "%level%"=="2" ( set "OPP=ZergBotEasy.dll" )
if "%level%"=="2" ( set "RACE=Zerg" )
if "%level%"=="3" ( set "OPP=ArenaBot.dll" )
if "%level%"=="3" ( set "RACE=Terran" )
echo.
echo Соперник: %OPP% (%RACE%)
arena.exe play --ai-a %OPP% --race-a %RACE%
pause
goto menu

:bots
set /p minutes=Сколько минут на матч (по умолчанию 10): 
if "%minutes%"=="" set minutes=10
arena.exe match --timeout %minutes%
pause
goto menu

:mybot
echo Положи свой DLL в папку игры: bwapi-data\AI\
set /p dll=Имя файла (например MyBot.dll): 
if "%dll%"=="" goto menu
arena.exe match --ai-b %dll% --timeout 10
pause
goto menu

:show
 call show.bat
 goto menu

:demo
echo Демо: зерг против протосса, два окна рядом, ускоренно.
arena.exe demo --ai-a ZergBot.dll --race-a Zerg --ai-b ProtossBot.dll --race-b Protoss
pause
goto menu

:stopall
arena.exe stop
pause
goto menu

:ai
echo Запускаю мост и эталонного клиента ИИ.
echo Клиент ИИ: ai-client.exe (эталон), протокол: docs\PROTOCOL-BRIDGE.md
start "" /B "%~dp0ai-client.exe" 7777
arena.exe ai --timeout 10
pause
goto menu

:bnetcfg
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\set-bnet-gateway.ps1"
pause
goto menu

:tui
call "%~dp0arena-tui.bat"
goto menu
