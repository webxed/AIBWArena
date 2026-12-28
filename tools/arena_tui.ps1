# AIBWArena — текстовое меню на PowerShell (без Python).
#
#   arena-tui.bat                  (или: powershell -ExecutionPolicy Bypass -File tools\arena_tui.ps1)
#   ... -Status                    показать статус и выйти
#
# Пункты: статус, установка, обновление из GitHub, шлюз Battle.net,
# вход в Battle.net, характеры ботов, ИИ-шпаргалка, запуск игры.
# Совместимо с Windows PowerShell 5.1 (кириллица — файл в UTF-8 с BOM).

param([switch]$Status, [switch]$CharactersOnly)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

$script:root = Split-Path -Parent $PSScriptRoot
$script:repo = 'webxed/AIBWArena'

# --------------------------------------------------------------------------
# Общие данные
# --------------------------------------------------------------------------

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

function Get-ResultsDir {
    $g = Get-GameDir
    if ($g) { return (Join-Path $g 'bwapi-data\results') }
    return $null
}

function Get-Bots {
    return ((Get-Content -LiteralPath (Join-Path $script:root 'bot_characters.json') -Raw -Encoding UTF8) | ConvertFrom-Json).bots
}

function ConvertTo-Ht($o) {
    if ($null -eq $o) { return $null }
    if ($o -is [pscustomobject]) {
        $h = @{}
        foreach ($p in $o.PSObject.Properties) { $h[$p.Name] = ConvertTo-Ht $p.Value }
        return $h
    }
    return $o
}

function Get-Custom {
    $f = Join-Path $script:root 'bot_characters_custom.json'
    if (-not (Test-Path -LiteralPath $f)) { return @{} }
    try {
        $j = (Get-Content -LiteralPath $f -Raw -Encoding UTF8) | ConvertFrom-Json
        if ($j -and $j.bots) { return (ConvertTo-Ht $j.bots) }
    } catch {}
    return @{}
}

function Save-Custom($custom) {
    $f = Join-Path $script:root 'bot_characters_custom.json'
    $o = @{ version = 1; bots = $custom }
    ($o | ConvertTo-Json -Depth 12) | Set-Content -LiteralPath $f -Encoding UTF8
}

function Get-BaseValues($cfg) {
    $vals = @{}
    $first = ($cfg.characters.PSObject.Properties | Select-Object -First 1).Value
    foreach ($pp in $cfg.params.PSObject.Properties) { $vals[$pp.Name] = [int]$first.values.PSObject.Properties[$pp.Name].Value }
    return $vals
}

function Read-BotValues($bot, $cfg) {
    $vals = Get-BaseValues $cfg
    $rd = Get-ResultsDir
    if ($rd) {
        $rf = Join-Path $rd $cfg.file
        if (Test-Path -LiteralPath $rf) {
            foreach ($line in (Get-Content -LiteralPath $rf -Encoding UTF8 -ErrorAction SilentlyContinue)) {
                if ($line -match '^\s*([^=]+)=(.*)$') {
                    $k = $Matches[1].Trim()
                    if ($vals.ContainsKey($k)) { try { $vals[$k] = [int]$Matches[2].Trim() } catch {} }
                }
            }
        }
    }
    return $vals
}

function Write-BotValues($cfg, $vals) {
    $rd = Get-ResultsDir
    if (-not $rd) { throw 'Игра не найдена — некуда писать bot_params_*.txt' }
    New-Item -ItemType Directory -Force -Path $rd | Out-Null
    $lines = @()
    foreach ($pp in $cfg.params.PSObject.Properties) { $k = $pp.Name; $lines += ("{0}={1}" -f $k, [int]$vals[$k]) }
    Set-Content -LiteralPath (Join-Path $rd $cfg.file) -Value $lines -Encoding UTF8
}

function Get-CharacterSets($bot, $cfg, $custom) {
    $sets = [ordered]@{}
    foreach ($cp in $cfg.characters.PSObject.Properties) {
        $v = @{}
        foreach ($pp in $cp.Value.values.PSObject.Properties) { $v[$pp.Name] = [int]$pp.Value }
        $sets[$cp.Name] = @{ title = [string]$cp.Value.title; values = $v }
    }
    if ($custom.ContainsKey($bot)) {
        $base = Get-BaseValues $cfg
        foreach ($name in @($custom[$bot].Keys)) {
            $m = @{}
            foreach ($k in $base.Keys) { $m[$k] = $base[$k] }
            foreach ($k in @($custom[$bot][$name].Keys)) { if ($m.ContainsKey($k)) { $m[$k] = [int]$custom[$bot][$name][$k] } }
            $sets[('user:' + $name)] = @{ title = ($name + ' (мой)'); values = $m }
        }
    }
    return $sets
}

function Find-Character($cfg, $vals, $sets) {
    foreach ($k in @($sets.Keys)) {
        $ok = $true
        foreach ($pn in $cfg.params.PSObject.Properties) {
            if ([int]$sets[$k].values[$pn.Name] -ne [int]$vals[$pn.Name]) { $ok = $false; break }
        }
        if ($ok) { return $k }
    }
    return $null
}

# --------------------------------------------------------------------------
# Статус
# --------------------------------------------------------------------------

function Get-StatusLines {
    $lines = @()
    $g = Get-GameDir
    if ($g) { $lines += "OK  Игра StarCraft 1.16.1 -- $g" } else { $lines += '--  Игра StarCraft 1.16.1 -- не найдена (game_dir.txt / game\)' }
    foreach ($e in 'arena.exe', 'arena-win.exe', 'ai-client.exe') {
        if (Test-Path -LiteralPath (Join-Path $script:root $e)) { $lines += "OK  $e" } else { $lines += "--  $e -- нет" }
    }
    $n = 0
    $bd = Join-Path $script:root 'bots'
    if (Test-Path -LiteralPath $bd) { $n = @(Get-ChildItem -LiteralPath $bd -Filter '*.dll' -File).Count }
    if ($n -ge 8) { $lines += "OK  Боты (bots\*.dll) -- $n DLL" } else { $lines += "--  Боты (bots\*.dll) -- $n" }
    foreach ($pair in @(@('tools\bwheadless\bwheadless.exe', 'bwheadless (патченный)'), @('tools\ffmpeg\ffmpeg.exe', 'ffmpeg'), @('tools\Chaoslauncher\Chaoslauncher - MultiInstance.exe', 'Chaoslauncher'))) {
        $p = Join-Path $script:root $pair[0]
        if (Test-Path -LiteralPath $p) { $lines += "OK  $($pair[1])" } else { $lines += "--  $($pair[1]) -- нет" }
    }
    if (Test-Path -LiteralPath (Join-Path $script:root 'tools\install.ps1')) { $lines += 'OK  Установщик -- tools\install.ps1' } else { $lines += '--  Установщик -- нет' }
    try {
        $srv = (Get-Content -LiteralPath (Join-Path $script:root 'servers.json') -Raw -Encoding UTF8) | ConvertFrom-Json
        if ($srv.gateway) { $lines += "OK  Шлюз Battle.net: $($srv.gateway) (LAN: $($srv.gateway_lan))" } else { $lines += '--  Шлюз Battle.net -- gateway пуст' }
    } catch { $lines += "--  servers.json -- ошибка: $_" }
    $rd = Get-ResultsDir
    if ($rd -and (Test-Path -LiteralPath $rd)) {
        $np = @(Get-ChildItem -LiteralPath $rd -Filter 'bot_params_*.txt' -File -ErrorAction SilentlyContinue).Count
        $lines += "OK  Характеры ботов -- $np файлов bot_params"
    } else { $lines += '--  Результаты игры (bwapi-data\results) -- нет' }
    return $lines
}

function Show-Status {
    Clear-Host
    Write-Host 'СТАТУС AIBWArena' -ForegroundColor Cyan
    Write-Host ''
    foreach ($l in (Get-StatusLines)) {
        if ($l.StartsWith('OK')) { Write-Host $l -ForegroundColor Green } else { Write-Host $l -ForegroundColor Yellow }
    }
}

function Pause-Key { Write-Host ''; Read-Host 'Enter — далее' | Out-Null }

# --------------------------------------------------------------------------
# Действия
# --------------------------------------------------------------------------

function Invoke-Install {
    $ps = Join-Path $script:root 'tools\install.ps1'
    if (-not (Test-Path -LiteralPath $ps)) { Write-Host 'нет tools\install.ps1' -ForegroundColor Yellow; Pause-Key; return }
    $g = Get-GameDir
    $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $ps, '-Dir', $script:root, '-NoLaunch')
    if ($g) { $a += @('-GameDir', $g) }
    & powershell @a
    Write-Host ''; Write-Host "установка: код $LASTEXITCODE"
    Pause-Key
}

function Invoke-Update {
    Clear-Host
    Write-Host 'ОБНОВЛЕНИЕ AIBWArena' -ForegroundColor Cyan; Write-Host ''
    if (Test-Path -LiteralPath (Join-Path $script:root '.git')) {
        & git -C $script:root pull --ff-only
        Write-Host "git pull: код $LASTEXITCODE"
        Pause-Key; return
    }
    try {
        $u = "https://api.github.com/repos/$($script:repo)/releases/latest"
        $rel = Invoke-RestMethod -Uri $u -Headers @{ 'User-Agent' = 'AIBWArena-TUI' } -TimeoutSec 20
        $asset = @($rel.assets | Where-Object { $_.name -like '*.zip' } | Select-Object -First 1)[0]
        if (-not $asset) { throw 'в последнем релизе нет zip-ассета' }
        Write-Host "релиз $($rel.tag_name): $($asset.name)"
        $cache = Join-Path $script:root 'cache'
        New-Item -ItemType Directory -Force -Path $cache | Out-Null
        $dst = Join-Path $cache $asset.name
        Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $dst -UseBasicParsing -TimeoutSec 300
        Expand-Archive -LiteralPath $dst -DestinationPath $script:root -Force
        Write-Host 'распаковано. Перезапустите TUI.'
    } catch {
        Write-Host ("release не скачан: " + $_.Exception.Message) -ForegroundColor Yellow
        Write-Host 'если репозиторий ещё не опубликован — это ожидаемо.'
    }
    Pause-Key
}

function Invoke-Gateway {
    $ps = Join-Path $script:root 'tools\set-bnet-gateway.ps1'
    if (-not (Test-Path -LiteralPath $ps)) { Write-Host 'нет tools\set-bnet-gateway.ps1'; Pause-Key; return }
    & powershell -NoProfile -ExecutionPolicy Bypass -File $ps
    Write-Host ''; Write-Host "шлюз Battle.net: код $LASTEXITCODE"
    Pause-Key
}

function Invoke-EnterBnet {
    $srv = $null
    try { $srv = (Get-Content -LiteralPath (Join-Path $script:root 'servers.json') -Raw -Encoding UTF8) | ConvertFrom-Json } catch { Write-Host "servers.json: $_"; Pause-Key; return }
    $opts = @()
    if ($srv.gateway) { $opts += @{ label = 'публичный'; gw = [string]$srv.gateway } }
    if ($srv.gateway_lan -and ([string]$srv.gateway_lan -ne [string]$srv.gateway)) { $opts += @{ label = 'локальный (LAN)'; gw = [string]$srv.gateway_lan } }
    if ($opts.Count -eq 0) { Write-Host 'gateway пуст в servers.json'; Pause-Key; return }
    $ch = 0
    if ($opts.Count -gt 1) {
        Clear-Host; Write-Host 'Войти в Battle.net — какой адрес?' -ForegroundColor Cyan
        for ($i = 0; $i -lt $opts.Count; $i++) { Write-Host ("  {0}. {1} — {2}" -f ($i + 1), $opts[$i].label, $opts[$i].gw) }
        Write-Host '  0. Назад'
        $r = Read-Host 'Выбор'
        if ($r -eq '0' -or -not $r) { return }
        $ch = [int]$r - 1
        if ($ch -lt 0 -or $ch -ge $opts.Count) { return }
    }
    $gw = $opts[$ch].gw
    $hostOnly = $gw.Split(':')[0]
    $exe = Join-Path $script:root 'arena.exe'
    if (-not (Test-Path -LiteralPath $exe)) { Write-Host 'нет arena.exe — сначала установите'; Pause-Key; return }
    $g = Get-GameDir
    if ($g) { $env:SC_GAME_DIR = $g }
    $bw = Join-Path $script:root 'tools\bwheadless\bwheadless.exe'
    if (Test-Path -LiteralPath $bw) { $env:SC_BWHEADLESS = $bw }
    $ch2 = Join-Path $script:root 'tools\Chaoslauncher\Chaoslauncher - MultiInstance.exe'
    if (Test-Path -LiteralPath $ch2) { $env:SC_LAUNCHER = $ch2 }
    $ff = Join-Path $script:root 'tools\ffmpeg'
    if (Test-Path -LiteralPath $ff) { $env:PATH = $ff + ';' + $env:PATH }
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
    } catch { }
    & $exe bnet --host $hostOnly
    Write-Host ''; Write-Host "вход в Battle.net: код $LASTEXITCODE"
    Pause-Key
}

function Invoke-StartGame {
    $b = Join-Path $script:root 'start.bat'
    if (Test-Path -LiteralPath $b) { & cmd /c $b } else { Write-Host 'нет start.bat'; Pause-Key }
}

function Show-AiHelp {
    Clear-Host
    Write-Host 'ИИ И СВОЙ БОТ' -ForegroundColor Cyan; Write-Host ''
    Write-Host 'Характеры — быстрый старт. Если у вас есть ИИ, бота можно прокачать:'
    Write-Host ''
    Write-Host '  локальный LLM-тренер параметров:'
    Write-Host '      python tools\train_bot.py --race zerg --rounds 3'
    Write-Host '      (нужен OpenAI-совместимый сервер, ARENA_LLM_BASE)'
    Write-Host '  LLM играет через TCP-мост:'
    Write-Host '      python tools\llm_client.py   +   arena.exe ai --ai-a IdleBot.dll --timeout 8'
    Write-Host '  свой бот DLL: arena.exe match --ai-b MyBot.dll --timeout 10'
    Write-Host '  свой ИИ на любом языке: docs\PROTOCOL-BRIDGE.md'
    Write-Host ''
    Write-Host 'TUI не трогает bot_params, пока вы сами не выберете характер;'
    Write-Host 'ИИ-тренер пишет те же bot_params_*.txt — TUI покажет их как «свои значения».'
    Write-Host 'Текущие значения можно сохранить как «мой характер» (локально, не в git).'
    Pause-Key
}

# --------------------------------------------------------------------------
# Характеры ботов
# --------------------------------------------------------------------------

function Show-BotChars($botName, $cfg, $custom) {
    while ($true) {
        Clear-Host
        $sets = Get-CharacterSets $botName $cfg $custom
        $vals = Read-BotValues $botName $cfg
        $cid = Find-Character $cfg $vals $sets
        Write-Host ("{0} — характер" -f $cfg.title) -ForegroundColor Cyan
        Write-Host ("сейчас: " + $(if ($cid) { $sets[$cid].title } else { 'свои значения' })) -ForegroundColor DarkGray
        Write-Host ''
        $ids = @($sets.Keys)
        for ($i = 0; $i -lt $ids.Count; $i++) {
            $s = $sets[$ids[$i]]
            $summary = (@($cfg.params.PSObject.Properties | ForEach-Object { $s.values[$_.Name] }) -join ' ')
            $mark = if ($ids[$i] -eq $cid) { ' *' } else { '' }
            Write-Host ("  {0}. {1} — {2}{3}" -f ($i + 1), $s.title, $summary, $mark)
        }
        Write-Host ("  {0}. Свои значения (ручной ввод)" -f ($ids.Count + 1))
        Write-Host ("  {0}. Сохранить текущие как «мой характер»" -f ($ids.Count + 2))
        Write-Host '  0. Назад'
        $r = Read-Host 'Выбор'
        if (-not $r -or $r -eq '0') { return }
        if ($r -match '^\d+$') {
            $n = [int]$r
            if ($n -ge 1 -and $n -le $ids.Count) {
                if (-not $cid) {
                    $ans = Read-Host 'Текущие значения не из пресетов (возможно, настроил ИИ). Перезаписать? [y/N]'
                    if ($ans -notmatch '^[yYдД]') { continue }
                }
                Write-BotValues $cfg $sets[$ids[$n - 1]].values
                Write-Host ("{0}: характер «{1}» записан." -f $cfg.title, $sets[$ids[$n - 1]].title) -ForegroundColor Green
                Pause-Key
            } elseif ($n -eq $ids.Count + 1) {
                $new = @{}
                foreach ($pp in $cfg.params.PSObject.Properties) {
                    $k = $pp.Name; $m = $cfg.params.PSObject.Properties[$k].Value
                    $cur = [int]$vals[$k]
                    $inp = Read-Host ("{0} [{1}..{2}] (сейчас {3})" -f $m.label, $m.min, $m.max, $cur)
                    if ($inp -match '^\d+$') {
                        $v = [int]$inp
                        if ($v -lt [int]$m.min -or $v -gt [int]$m.max) { Write-Host "  вне диапазона $($m.min)..$($m.max) — оставляю $cur" -ForegroundColor Yellow; $v = $cur }
                        $new[$k] = $v
                    } else { $new[$k] = $cur }
                }
                Write-BotValues $cfg $new
                Write-Host 'сохранено.' -ForegroundColor Green; Pause-Key
            } elseif ($n -eq $ids.Count + 2) {
                $name = Read-Host 'Имя характера (Enter — отмена)'
                if ($name) {
                    $vals = Read-BotValues $botName $cfg
                    if (-not $custom.ContainsKey($botName)) { $custom[$botName] = @{} }
                    $custom[$botName][$name] = @{}
                    foreach ($k in @($vals.Keys)) { $custom[$botName][$name][$k] = [int]$vals[$k] }
                    Save-Custom $custom
                    Write-Host ("Сохранён характер «{0}» → bot_characters_custom.json" -f $name) -ForegroundColor Green
                    Pause-Key
                }
            }
        }
    }
}

function Show-AllChars($bots, $custom) {
    $first = ($bots.PSObject.Properties | Select-Object -First 1).Value
    $ids = @($first.characters.PSObject.Properties.Name)
    Clear-Host
    Write-Host 'Характер для ВСЕХ ботов' -ForegroundColor Cyan
    for ($i = 0; $i -lt $ids.Count; $i++) {
        Write-Host ("  {0}. {1}" -f ($i + 1), $first.characters.PSObject.Properties[$ids[$i]].Value.title)
    }
    Write-Host '  0. Назад'
    $r = Read-Host 'Выбор'
    if (-not $r -or $r -eq '0') { return }
    if ($r -notmatch '^\d+$') { return }
    $n = [int]$r
    if ($n -lt 1 -or $n -gt $ids.Count) { return }
    $cid = $ids[$n - 1]
    foreach ($bp in $bots.PSObject.Properties) {
        $cfg = $bp.Value
        if ($cfg.characters.PSObject.Properties[$cid]) {
            $sets = Get-CharacterSets $bp.Name $cfg $custom
            Write-BotValues $cfg $sets[$cid].values
            Write-Host ("{0}: «{1}»" -f $cfg.title, $sets[$cid].title)
        }
    }
    Pause-Key
}

function Show-Characters {
    if (-not (Get-ResultsDir)) { Write-Host 'Игра не найдена: характерам некуда писать bot_params_*.txt.'; Pause-Key; return }
    $bots = Get-Bots
    $custom = Get-Custom
    while ($true) {
        Clear-Host
        Write-Host 'ХАРАКТЕРЫ БОТОВ' -ForegroundColor Cyan; Write-Host ''
        $props = @($bots.PSObject.Properties)
        for ($i = 0; $i -lt $props.Count; $i++) {
            $cfg = $props[$i].Value
            $vals = Read-BotValues $props[$i].Name $cfg
            $sets = Get-CharacterSets $props[$i].Name $cfg $custom
            $cid = Find-Character $cfg $vals $sets
            $ttl = if ($cid) { $sets[$cid].title } else { 'свои значения' }
            Write-Host ("  {0}. {1,-14} — {2}" -f ($i + 1), $cfg.title, $ttl)
        }
        Write-Host ("  {0}. Характер для ВСЕХ ботов…" -f ($props.Count + 1))
        Write-Host '  0. Назад'
        $r = Read-Host 'Выбор'
        if (-not $r -or $r -eq '0') { return }
        if ($r -notmatch '^\d+$') { continue }
        $n = [int]$r
        if ($n -ge 1 -and $n -le $props.Count) {
            Show-BotChars $props[$n - 1].Name $props[$n - 1].Value $custom
        } elseif ($n -eq $props.Count + 1) {
            Show-AllChars $bots $custom
        }
    }
}

# --------------------------------------------------------------------------
# Главное меню
# --------------------------------------------------------------------------

if ($Status) {
    foreach ($l in (Get-StatusLines)) { Write-Host $l }
    exit 0
}

if ($CharactersOnly) {
    Show-Characters
    exit 0
}

while ($true) {
    Clear-Host
    Write-Host 'AIBWArena — меню' -ForegroundColor Cyan
    Write-Host ("  {0}" -f $script:root) -ForegroundColor DarkGray
    Write-Host ''
    Write-Host '  1. Статус и диагностика'
    Write-Host '  2. Установить / доустановить (install.ps1)'
    Write-Host '  3. Обновить AIBWArena из GitHub'
    Write-Host '  4. Battle.net: обновить шлюз из servers.json'
    Write-Host '  5. Войти в Battle.net (наш сервер)'
    Write-Host '  6. Характеры ботов'
    Write-Host '  7. ИИ и свой бот — шпаргалка'
    Write-Host '  8. Запустить игру (start.bat)'
    Write-Host '  0. Выход'
    $c = Read-Host 'Выбор'
    if (-not $c) { continue }
    try {
        switch ($c.Trim()) {
            '1' { Show-Status; Pause-Key }
            '2' { Invoke-Install }
            '3' { Invoke-Update }
            '4' { Invoke-Gateway }
            '5' { Invoke-EnterBnet }
            '6' { Show-Characters }
            '7' { Show-AiHelp }
            '8' { Invoke-StartGame }
            '0' { exit 0 }
        }
    } catch {
        Write-Host ("Ошибка: " + $_.Exception.Message) -ForegroundColor Red
        Pause-Key
    }
}
