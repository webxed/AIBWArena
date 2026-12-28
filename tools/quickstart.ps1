# AIBWArena — консольные сценарии (PowerShell 5.1, без Python).
# Вызывается из AIBWArena.bat в корне.
#
#   1. ИИ — учить бота
#   2. Сетевая игра: выбрал расу → го в наш Battle.net
#   3. Просто поиграть (локально)
#   4. Диагностика / установка

param([switch]$QuickPlay)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
$script:root = Split-Path -Parent $PSScriptRoot

function Get-GameDir {
    $cands = @()
    $f = Join-Path $script:root 'game_dir.txt'
    if (Test-Path -LiteralPath $f) {
        $v = (Get-Content -LiteralPath $f -TotalCount 1 -ErrorAction SilentlyContinue)
        if ($v) {
            $p = $v.Trim()
            if ($p -and -not [IO.Path]::IsPathRooted($p)) { $p = Join-Path $script:root $p }
            if ($p) { $cands += $p }
        }
    }
    if ($env:SC_GAME_DIR) { $cands += $env:SC_GAME_DIR }
    $cands += (Join-Path $script:root 'game')
    $cands += 'C:\Program Files (x86)\Starcraft'
    foreach ($c in $cands) {
        if ($c -and (Test-Path -LiteralPath (Join-Path $c 'StarCraft.exe'))) { return (Resolve-Path -LiteralPath $c).Path }
    }
    return $null
}

function Set-LauncherRegistry([string]$g) {
    # Chaoslauncher берёт InstallPath из реестра; без него на чужой машине игра не найдётся.
    try {
        $reg = 'HKCU:\Software\Blizzard Entertainment\Starcraft'
        if (-not (Test-Path -Path $reg)) { New-Item -Path $reg -Force | Out-Null }
        Set-ItemProperty -Path $reg -Name 'InstallPath' -Value $g
        $en = 'HKCU:\Software\Chaoslauncher\PluginsEnabled'
        if (-not (Test-Path -Path $en)) { New-Item -Path $en -Force | Out-Null }
        Set-ItemProperty -Path $en -Name 'BWAPI 4.4.0 Injector [RELEASE]' -Value '1'
        Set-ItemProperty -Path $en -Name 'W-MODE 1.02' -Value '1'
    } catch { }
    try {
        $hklm = 'HKLM:\SOFTWARE\WOW6432Node\Blizzard Entertainment\Starcraft'
        if (-not (Test-Path -Path $hklm)) { New-Item -Path $hklm -Force | Out-Null }
        Set-ItemProperty -Path $hklm -Name 'InstallPath' -Value $g
        Set-ItemProperty -Path $hklm -Name 'Program' -Value (Join-Path $g 'StarCraft.exe')
    } catch {
        Write-Host ''
        Write-Host 'ВНИМАНИЕ: не смог прописать путь игры в HKLM (нужны права администратора).' -ForegroundColor Yellow
        Write-Host 'Если откроется игра из Program Files вместо папки game\ — запустите AIBWArena.bat от имени администратора.' -ForegroundColor Yellow
    }
}

function Set-GameEnv {    $g = Get-GameDir
    if (-not $g) { return $false }
    $env:SC_GAME_DIR = $g
    Set-LauncherRegistry $g
    $bw = Join-Path $script:root 'tools\bwheadless\bwheadless.exe'
    if (Test-Path -LiteralPath $bw) { $env:SC_BWHEADLESS = $bw }
    $ch = Join-Path $script:root 'tools\Chaoslauncher\Chaoslauncher - MultiInstance.exe'
    if (Test-Path -LiteralPath $ch) { $env:SC_LAUNCHER = $ch }
    $ff = Join-Path $script:root 'tools\ffmpeg'
    if (Test-Path -LiteralPath $ff) { $env:PATH = $ff + ';' + $env:PATH }
    return $true
}

function Wait-Enter { Write-Host ''; Read-Host 'Enter — в меню' | Out-Null }

function Get-PythonCmd {
    $c = Get-Command python -ErrorAction SilentlyContinue
    if ($c) { return @($c.Source) }
    $p = Get-Command py -ErrorAction SilentlyContinue
    if ($p) { return @($p.Source, '-3') }
    return $null
}

function Test-LlmServer {
    $base = if ($env:ARENA_LLM_BASE) { $env:ARENA_LLM_BASE } else { 'http://127.0.0.1:8090/v1' }
    try {
        $u = [Uri]$base
        $client = New-Object Net.Sockets.TcpClient
        $ar = $client.BeginConnect($u.Host, $u.Port, $null, $null)
        $ok = $ar.AsyncWaitHandle.WaitOne(700)
        $connected = ($ok -and $client.Connected)
        $client.Close()
        return $connected
    } catch { return $false }
}

# --------------------------------------------------------------------------
# 1. ИИ — учить бота
# --------------------------------------------------------------------------

function Invoke-LlmTrainer {
    Clear-Host
    Write-Host 'LLM-ТРЕНЕР — ПОДОБРАТЬ ПАРАМЕТРЫ БОТА' -ForegroundColor Cyan
    Write-Host 'Тренер гоняет матчи и просит локальную LLM улучшить характер бота.'
    Write-Host ''
    Write-Host '  За какого бота учим?'
    Write-Host '    1. ZergBot     (zerg)'
    Write-Host '    2. ProtossBot  (protoss)'
    Write-Host '    3. ArenaBot    (arena)'
    Write-Host '    4. RushBot     (rush)'
    Write-Host '    0. Назад'
    $r = Read-Host 'Выбор'
    $races = @{ '1' = 'zerg'; '2' = 'protoss'; '3' = 'arena'; '4' = 'rush' }
    if (-not $r -or $r -eq '0' -or -not $races.ContainsKey($r.Trim())) { return }
    $race = $races[$r.Trim()]
    $rounds = Read-Host 'Сколько раундов? (Enter — 3)'
    if ($rounds -notmatch '^\d+$') { $rounds = '3' }

    $py = @(Get-PythonCmd)
    if ($py.Count -eq 0) {
        Write-Host ''
        Write-Host 'Для LLM-тренера нужен Python 3.10+ (python.org). Установи и повтори.' -ForegroundColor Yellow
        Wait-Enter; return
    }
    if (-not (Test-LlmServer)) {
        $base = if ($env:ARENA_LLM_BASE) { $env:ARENA_LLM_BASE } else { 'http://127.0.0.1:8090/v1' }
        Write-Host ''
        Write-Host ("LLM-сервер не отвечает: " + $base) -ForegroundColor Yellow
        Write-Host 'Запусти свой OpenAI-совместимый сервер (ARENA_LLM_BASE) и повтори.'
        $ans = Read-Host 'Всё равно запустить? [y/N]'
        if ($ans -notmatch '^[yYдД]') { Wait-Enter; return }
    }
    if (-not (Set-GameEnv)) { Write-Host 'Игра не найдена.' -ForegroundColor Yellow; Wait-Enter; return }
    $env:SC_RESULTS_DIR = (Join-Path $env:SC_GAME_DIR 'bwapi-data\results')
    Clear-Host
    Write-Host ("Запускаю тренера: бот $race, раундов $rounds ...") -ForegroundColor Green
    Write-Host ''
    $pyExe = $py[0]
    $pyRest = @()
    if ($py.Count -gt 1) { $pyRest = $py[1..($py.Count - 1)] }
    & $pyExe @pyRest (Join-Path $script:root 'tools\train_bot.py') --race $race --rounds $rounds
    Write-Host ''
    Write-Host "тренер завершён (код $LASTEXITCODE)"
    Wait-Enter
}

function Start-MyAiBridge {
    Clear-Host
    Write-Host 'МОЙ ИИ ЧЕРЕЗ TCP-МОСТ' -ForegroundColor Cyan
    Write-Host ''
    Write-Host '  1. В отдельном окне запусти своего ИИ-клиента:'
    Write-Host '         python tools\llm_client.py'
    Write-Host '     (или свой клиент; протокол — docs\PROTOCOL-BRIDGE.md; слушает 127.0.0.1:7777)'
    Write-Host ''
    Write-Host '  2. Ниже нажми Enter — запущу игру:'
    Write-Host '         arena.exe ai --ai-a IdleBot.dll'
    Write-Host ''
    Write-Host '  Твой ИИ будет играть за зергов против IdleBot.'
    Write-Host ''
    $ans = Read-Host 'Запустить arena ai сейчас? [y/N]'
    if ($ans -match '^[yYдД]') {
        if (-not (Set-GameEnv)) { Write-Host 'Игра не найдена.' -ForegroundColor Yellow; Wait-Enter; return }
        & (Join-Path $script:root 'arena.exe') ai --ai-a IdleBot.dll
        Write-Host ''
        Write-Host "arena ai завершён (код $LASTEXITCODE)"
        Wait-Enter
    }
}

function Show-AiHelp {
    Clear-Host
    Write-Host 'ИИ — КАК ЭТО УСТРОЕНО' -ForegroundColor Cyan
    Write-Host ''
    Write-Host 'Варианты:'
    Write-Host '  • LLM-тренер (tools\train_bot.py) — локальная модель смотрит матчи и'
    Write-Host '    подбирает числа в bwapi-data\results\bot_params_<бот>.txt.'
    Write-Host '    Нужны Python 3.10+ и OpenAI-совместимый сервер (ARENA_LLM_BASE,'
    Write-Host '    по умолчанию http://127.0.0.1:8090/v1).'
    Write-Host '  • ИИ через TCP-мост — ваш код (Python и т.д.) говорит с BridgeBot'
    Write-Host '    по протоколу docs\PROTOCOL-BRIDGE.md (порт 7777).'
    Write-Host '  • Свой DLL-бот — 32-битная DLL BWAPI (bots\Source).'
    Write-Host '  • Характеры — готовые числа: агрессор / экономист / оборонщик / свои.'
    Write-Host ''
    Write-Host 'Текущие значения, не совпавшие с пресетами, TUI показывает как «свои» и'
    Write-Host 'не затирает без подтверждения.'
    Wait-Enter
}

function Show-AiMenu {
    while ($true) {
        Clear-Host
        Write-Host 'ИИ — УЧИТЬ БОТА' -ForegroundColor Cyan
        Write-Host ''
        Write-Host '  1. LLM-тренер: подобрать параметры бота (train_bot.py)'
        Write-Host '  2. Мой ИИ играет через TCP-мост (arena ai)'
        Write-Host '  3. Характеры ботов — ручная настройка'
        Write-Host '  4. Как это устроено — кратко'
        Write-Host '  0. Назад'
        $c = Read-Host 'Выбор'
        switch ($c.Trim()) {
            '1' { Invoke-LlmTrainer }
            '2' { Start-MyAiBridge }
            '3' { Show-Settings }
            '4' { Show-AiHelp }
            '0' { return }
        }
    }
}

# --------------------------------------------------------------------------
# 2. Сетевая игра
# --------------------------------------------------------------------------

function Set-AutoMenuRace([string]$race) {
    $g = Get-GameDir
    if (-not $g) { return }
    $ini = Join-Path $g 'bwapi-data\bwapi.ini'
    if (-not (Test-Path -LiteralPath $ini)) { return }
    $lines = [IO.File]::ReadAllLines($ini, [Text.Encoding]::UTF8)
    $sec = ''
    $done = $false
    for ($i = 0; $i -lt $lines.Length; $i++) {
        $l = $lines[$i].Trim()
        if ($l.StartsWith('[') -and $l.EndsWith(']')) { $sec = $l.Trim('[', ']').ToLower(); continue }
        if ($sec -eq 'auto_menu' -and $l -match '^race\s*=') { $lines[$i] = 'race = ' + $race; $done = $true }
    }
    if ($done) { [IO.File]::WriteAllLines($ini, $lines, (New-Object Text.UTF8Encoding($false))) }
}

function Enter-BattleNet([string]$race, [string]$ai = '') {
    $srv = $null
    try { $srv = (Get-Content -LiteralPath (Join-Path $script:root 'servers.json') -Raw -Encoding UTF8) | ConvertFrom-Json } catch { Write-Host "servers.json: $_"; Wait-Enter; return }
    $opts = @()
    if ($srv.gateway) { $opts += @{ label = 'публичный'; gw = [string]$srv.gateway } }
    if ($srv.gateway_lan -and ([string]$srv.gateway_lan -ne [string]$srv.gateway)) { $opts += @{ label = 'локальный (LAN)'; gw = [string]$srv.gateway_lan } }
    if ($opts.Count -eq 0) { Write-Host 'gateway пуст в servers.json'; Wait-Enter; return }
    $ch = 0
    if ($opts.Count -gt 1) {
        Clear-Host
        Write-Host 'НАШ BATTLE.NET — какой адрес?' -ForegroundColor Cyan
        for ($i = 0; $i -lt $opts.Count; $i++) { Write-Host ("  {0}. {1} — {2}" -f ($i + 1), $opts[$i].label, $opts[$i].gw) }
        Write-Host '  0. Назад'
        $r = Read-Host 'Выбор'
        if ($r -eq '0' -or -not $r) { return }
        $ch = [int]$r - 1
        if ($ch -lt 0 -or $ch -ge $opts.Count) { return }
    }
    $hostOnly = $opts[$ch].gw.Split(':')[0]
    if (-not (Set-GameEnv)) { Write-Host 'Игра не найдена.' -ForegroundColor Yellow; Wait-Enter; return }
    Set-AutoMenuRace $race
    Clear-Host
    if ($ai) {
        Write-Host ("Готовый бот $ai ($race). Вхожу в Battle.net через $hostOnly ...") -ForegroundColor Green
    } else {
        Write-Host ("Ручная игра: $race. Вхожу в Battle.net через $hostOnly ...") -ForegroundColor Green
    }
    $a = @('bnet', '--host', $hostOnly)
    if ($ai) { $a += @('--ai', $ai) }
    & (Join-Path $script:root 'arena.exe') @a
    Write-Host ''
    Write-Host "Battle.net: код $LASTEXITCODE"
    if ($ai) {
        Write-Host 'Войди в аккаунт → Create Game → выбери карту → OK. Твой бот играет сам.'
    } else {
        Write-Host 'Войди в аккаунт и ищи соперника в лобби. Матчмейкинга нет — всё руками.'
    }
    Write-Host 'Расписание и правила: docs\EVENT.md.'
    Wait-Enter
}

function Start-NetworkGame {
    while ($true) {
        Clear-Host
        Write-Host 'СЕТЕВАЯ ИГРА' -ForegroundColor Cyan
        Write-Host ''
        Write-Host '  1. Готовый бот из комплекта (сам играет за тебя)'
        Write-Host '  2. Свой ИИ через TCP-мост (BridgeBot — терран)'
        Write-Host '  3. Ручная игра (я сам)'
        Write-Host '  4. Бот против бота в сети — как устроить (подсказка)'
        Write-Host '  0. Назад'
        $m = Read-Host 'Выбор'
        if ($null -eq $m -or $m.Trim() -eq '' -or $m.Trim() -eq '0') { return }
        $m = $m.Trim()

        if ($m -eq '1') {
            Clear-Host
            Write-Host 'ГОТОВЫЙ БОТ В СЕТИ — КТО ИГРАЕТ?' -ForegroundColor Cyan
            Write-Host ''
            Write-Host '  1. ZergBot      — зерг'
            Write-Host '  2. ProtossBot   — протосс'
            Write-Host '  3. ArenaBot     — терран'
            Write-Host '  4. RushBot      — терран (агрессивный)'
            Write-Host '  5. ZergBotEasy  — зерг (простой)'
            Write-Host '  0. Назад'
            $b = Read-Host 'Выбор'
            if ($null -eq $b) { continue }
            $b = $b.Trim()
            $bots = @{
                '1' = @{ dll = 'ZergBot.dll'; race = 'Zerg' }
                '2' = @{ dll = 'ProtossBot.dll'; race = 'Protoss' }
                '3' = @{ dll = 'ArenaBot.dll'; race = 'Terran' }
                '4' = @{ dll = 'RushBot.dll'; race = 'Terran' }
                '5' = @{ dll = 'ZergBotEasy.dll'; race = 'Zerg' }
            }
            if (-not $bots.ContainsKey($b)) { continue }
            $dll = $bots[$b].dll
            $g = Get-GameDir
            if ($g -and -not (Test-Path -LiteralPath (Join-Path $g ("bwapi-data\AI\" + $dll)))) {
                Write-Host ("Нет файла бота: " + (Join-Path $g ("bwapi-data\AI\" + $dll))) -ForegroundColor Yellow
                Wait-Enter
                continue
            }
            Enter-BattleNet $bots[$b].race $dll
            return
        }

        if ($m -eq '2') {
            Clear-Host
            Write-Host 'СВОЙ ИИ ЧЕРЕЗ TCP-МОСТ — BridgeBot (терран)' -ForegroundColor Cyan
            Write-Host ''
            Write-Host '  В отдельном окне запусти своего ИИ-клиента (эталонный):'
            Write-Host '      python tools\bridge_client.py 7777'
            Write-Host '  Клиент слушает 127.0.0.1:7777; протокол — docs\PROTOCOL-BRIDGE.md.'
            Write-Host '  В Battle.net BridgeBot будет управлять терраном.'
            Write-Host ''
            $ans = Read-Host 'Запустить Battle.net с BridgeBot сейчас? [y/N]'
            if ($ans -match '^[yYдД]') { Enter-BattleNet 'Terran' 'BridgeBot.dll'; return }
            continue
        }

        if ($m -eq '3') {
            Clear-Host
            Write-Host 'РУЧНАЯ ИГРА В СЕТИ' -ForegroundColor Cyan
            Write-Host ''
            Write-Host '  За кого играть? (Enter — зерг)'
            Write-Host '    1. Терран'
            Write-Host '    2. Зерг'
            Write-Host '    3. Протосс'
            Write-Host '    4. Случайно'
            Write-Host '    0. Назад'
            $r = Read-Host 'Выбор'
            if ($null -eq $r -or $r.Trim() -eq '' -or $r.Trim() -eq '0') { continue }
            $races = @{ '1' = 'Terran'; '2' = 'Zerg'; '3' = 'Protoss'; '4' = 'Random' }
            if (-not $races.ContainsKey($r.Trim())) { continue }
            Enter-BattleNet $races[$r.Trim()]
            return
        }

        if ($m -eq '4') {
            Clear-Host
            Write-Host 'БОТ ПРОТИВ БОТА В СЕТИ (зритель)' -ForegroundColor Cyan
            Write-Host ''
            Write-Host '  Нужны ДВА клиента/аккаунта Battle.net (можно два ПК или два окна).'
            Write-Host '    Клиент A: Сетевая игра → Готовый бот → ZergBot → создать игру (Create Game).'
            Write-Host '    Клиент B: Сетевая игра → Готовый бот → ProtossBot → Join → имя игры.'
            Write-Host '  Когда второй войдёт в лобби, StarCraft сам начнёт матч.'
            Write-Host '  Оба бота играют сами, человек только смотрит.'
            Write-Host '  Для скорости: в bwapi.ini на ОБОИХ клиентах speed_override = 12.'
            Wait-Enter
            continue
        }
    }
}

# --------------------------------------------------------------------------
# 3. Просто поиграть — локально
# --------------------------------------------------------------------------

function Play-VsBot {
    Clear-Host
    Write-Host 'ИГРАТЬ ПРОТИВ БОТА' -ForegroundColor Cyan
    Write-Host ''
    Write-Host '  Кого ставим соперником? (Enter — обычный)'
    Write-Host '    1. Слабый  (IdleBot — почти не играет)'
    Write-Host '    2. Обычный (ZergBotEasy)'
    Write-Host '    3. Сильный (ArenaBot — вынесет)'
    Write-Host '    0. Назад'
    $lvl = Read-Host 'Выбор'
    if ($lvl -eq '0') { return }
    $opp = 'ZergBotEasy.dll'; $race = 'Zerg'
    if ($lvl -eq '1') { $opp = 'IdleBot.dll'; $race = 'Terran' }
    if ($lvl -eq '3') { $opp = 'ArenaBot.dll'; $race = 'Terran' }
    if (-not (Set-GameEnv)) { Write-Host 'Игра не найдена.' -ForegroundColor Yellow; Wait-Enter; return }
    Clear-Host
    Write-Host "Запускаю игру: вы против $opp ..." -ForegroundColor Green
    & (Join-Path $script:root 'arena.exe') play --ai-a $opp --race-a $race
    Write-Host ''
    Write-Host "игра завершена (код $LASTEXITCODE)"
    Wait-Enter
}

function Start-Demo {
    if (-not (Set-GameEnv)) { Write-Host 'Игра не найдена.' -ForegroundColor Yellow; Wait-Enter; return }
    Clear-Host
    Write-Host 'СМОТРЕТЬ БОЙ БОТОВ: зерг против протосса, два окна рядом' -ForegroundColor Cyan
    & (Join-Path $script:root 'arena.exe') demo --ai-a ZergBot.dll --race-a Zerg --ai-b ProtossBot.dll --race-b Protoss
    Write-Host ''
    Write-Host "бой завершён (код $LASTEXITCODE)"
    Wait-Enter
}

function Show-LocalMenu {
    while ($true) {
        Clear-Host
        Write-Host 'ПРОСТО ПОИГРАТЬ — ЛОКАЛЬНО' -ForegroundColor Cyan
        Write-Host ''
        Write-Host '  1. Играть против бота (Enter)'
        Write-Host '  2. Смотреть бой ботов'
        Write-Host '  0. Назад'
        $c = Read-Host 'Выбор'
        if ($null -eq $c) { return }
        if ([string]::IsNullOrWhiteSpace($c)) { $c = '1' }
        switch ($c.Trim()) {
            '1' { Play-VsBot }
            '2' { Start-Demo }
            '0' { return }
        }
    }
}

# --------------------------------------------------------------------------
# 4. Диагностика / установка
# --------------------------------------------------------------------------

function Show-Settings {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'arena_tui.ps1') -CharactersOnly
}

function Show-Diag {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'arena_tui.ps1') -Status
    Write-Host ''
    $ans = Read-Host 'Запустить установку/починку (install.ps1)? [y/N]'
    if ($ans -match '^[yYдД]') {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'install.ps1') -Dir $script:root -NoLaunch
        Wait-Enter
    }
}

# ---------------------------------------------------------------------------

if ($QuickPlay) {
    if (-not (Get-GameDir)) {
        Write-Host 'Игра StarCraft 1.16.1 не найдена.' -ForegroundColor Yellow
        Write-Host 'Запусти install.bat (можно с -GameUrl или -GameCode) или положи игру в game\StarCraft.exe.'
        exit 1
    }
    if (-not (Set-GameEnv)) { Write-Host 'Игра не найдена.' -ForegroundColor Yellow; exit 1 }
    Clear-Host
    Write-Host 'БЫСТРЫЙ СТАРТ: вы против ZergBotEasy (Zerg)' -ForegroundColor Cyan
    & (Join-Path $script:root 'arena.exe') play --ai-a ZergBotEasy.dll --race-a Zerg
    $rc = $LASTEXITCODE
    Write-Host ''
    Write-Host "игра завершена (код $rc)"
    Wait-Enter
    exit $rc
}

if (-not (Get-GameDir)) {
    Clear-Host
    Write-Host 'Игра StarCraft 1.16.1 не найдена.' -ForegroundColor Yellow
    Write-Host ''
    Write-Host 'Положи игру в папку game\ рядом с этим файлом (game\StarCraft.exe).'
    Write-Host 'Если её ещё нет — распакуй Starcraft_1161.7z в game\ (пароль AIBWArena).'
    Write-Host ''
    $ans = Read-Host 'Запустить установку сейчас? [y/N]'
    if ($ans -match '^[yYдД]') {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'install.ps1') -Dir $script:root -NoLaunch
        Wait-Enter
    } else { exit 0 }
}

while ($true) {
    Clear-Host
    Write-Host 'AIBWArena' -ForegroundColor Cyan
    Write-Host ''
    Write-Host '  1. ИИ — учить бота'
    Write-Host '  2. Сетевая игра'
    Write-Host '  3. Просто поиграть (локально) — Enter'
    Write-Host '  4. Диагностика / установка'
    Write-Host '  0. Выход'
    $c = Read-Host 'Выбор'
    if ($null -eq $c) { continue }
    if ([string]::IsNullOrWhiteSpace($c)) { $c = '3' }
    try {
        switch ($c.Trim()) {
            '1' { Show-AiMenu }
            '2' { Start-NetworkGame }
            '3' { Show-LocalMenu }
            '4' { Show-Diag }
            '0' { exit 0 }
        }
    } catch {
        Write-Host ("Ошибка: " + $_.Exception.Message) -ForegroundColor Red
        Wait-Enter
    }
}
