# Собирает тонкий архив AIBWArena: движок + лаунчеры + инструменты.
#
#   .\pack.ps1
#   .\pack.ps1 -Launcher
#
# В архив НЕ входит StarCraft: игру пользователь ставит сам.
# Результат: build/aibwarena-<версия>.zip
#
# В архив входит патченный bwheadless из vendor\bwheadless\bwheadless.exe (можно переопределить -BwHeadless).
# Chaoslauncher в архив не кладётся: исходники по ссылке в INSTALL.md.

param(
    [switch]$Launcher,
    [string]$Version = (Get-Date -Format 'yyyyMMdd'),
    [string]$OutDir = '',
    [string]$DistDir = '',
    [string]$DocsDir = '',
    [string]$BotsDir = '',
    [string]$BwHeadless = ''
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $root 'build' }
if (-not $DistDir) { $DistDir = Join-Path $root 'arena\target\release' }
if (-not $DocsDir) { $DocsDir = Join-Path $root 'docs' }
if (-not $BotsDir) { $BotsDir = Join-Path $root 'bots\Release' }

$suffix = if ($Launcher) { '-launcher' } else { '' }
$name = "aibwarena$suffix-$Version"
$stage = Join-Path $OutDir $name
$zip = Join-Path $OutDir ($name + '.zip')

if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Force -Path $stage | Out-Null

Write-Host "сборка $name"

# 1. Движок
foreach ($exe in 'arena.exe', 'arena-win.exe', 'ai-client.exe') {
    $src = Join-Path $DistDir $exe
    if (-not (Test-Path $src)) { throw "нет $src — сначала cargo build --release в arena/" }
    Copy-Item $src $stage -Force
}

# 2. Лаунчеры
Copy-Item (Join-Path $root 'launcher\*') $stage -Force
Copy-Item (Join-Path $root 'install.bat') $stage -Force
foreach ($rootDoc in 'README.md', 'README.ru.md', 'INSTALL.md', 'LICENSE', 'CREDITS.md') {
    $p = Join-Path $root $rootDoc
    if (Test-Path $p) { Copy-Item $p $stage -Force }
}

# 2.5. Боты (32-битные DLL) — без них не работают режимы с ботами
$botMap = [ordered]@{
    'ArenaBot.dll'    = 'ExampleAIModule.dll'
    'RushBot.dll'     = 'RushBot.dll'
    'ZergBot.dll'     = 'ZergBot.dll'
    'ZergBotEasy.dll' = 'ZergBotEasy.dll'
    'ProtossBot.dll'  = 'ProtossBot.dll'
    'RefBot.dll'      = 'RefBot.dll'
    'IdleBot.dll'     = 'IdleBot.dll'
    'BridgeBot.dll'   = 'BridgeBot.dll'
}
$botsStage = Join-Path $stage 'bots'
New-Item -ItemType Directory -Force -Path $botsStage | Out-Null
$missing = @()
foreach ($name in $botMap.Keys) {
    $src = Join-Path $BotsDir $botMap[$name]
    if (Test-Path $src) { Copy-Item $src (Join-Path $botsStage $name) -Force }
    else { $missing += $botMap[$name] }
}
if ($missing.Count -gt 0) {
    throw "нет DLL ботов в $BotsDir : $($missing -join ', ') — соберите bots\*.vcxproj (Release|Win32, /p:PlatformToolset=v143)"
}
Write-Host "  боты: $($botMap.Count) DLL -> bots\"

# 3. Инструменты (скрипты, без локальных путей)
$tools = Join-Path $stage 'tools'
New-Item -ItemType Directory -Force -Path $tools | Out-Null
Copy-Item (Join-Path $root 'tools\*.py') $tools -Force
Copy-Item (Join-Path $root 'tools\*.ps1') $tools -Force
$showSrc = Join-Path $root 'tools\show'
if (Test-Path $showSrc) {
    $showDst = Join-Path $tools 'show'
    New-Item -ItemType Directory -Force -Path $showDst | Out-Null
    Copy-Item (Join-Path $showSrc '*.py') $showDst -Force
    Copy-Item (Join-Path $showSrc '*.md') $showDst -Force
    Copy-Item (Join-Path $showSrc 'show.local.example.json') $showDst -Force
    if (Test-Path (Join-Path $showSrc 'game_names.txt')) { Copy-Item (Join-Path $showSrc 'game_names.txt') $showDst -Force }
}
Copy-Item (Join-Path $root 'vendor\7zip\7zr.exe') $tools -Force

# 4. Документация
$docs = Join-Path $stage 'docs'
New-Item -ItemType Directory -Force -Path $docs | Out-Null
$publicDocs = 'DIAGRAMS.md', 'EVENT.md', 'GITHUB-RISK.md', 'INSTALL-SIMPLE.md', 'LOCAL-MODEL.md', 'LOCAL-MODEL-PLAY.md', 'MEDIA.md', 'NETWORK-TEST.md', 'ONLINE.md', 'PROTOCOL-BRIDGE.md', 'REFERENCES.md', 'SHOW.md'
foreach ($docName in $publicDocs) {
    $p = Join-Path $DocsDir $docName
    if (Test-Path $p) { Copy-Item $p $docs -Force }
}
$diagrams = Join-Path $DocsDir 'diagrams'
if (Test-Path $diagrams) {
    $dg = Join-Path $docs 'diagrams'
    New-Item -ItemType Directory -Force -Path $dg | Out-Null
    Copy-Item (Join-Path $diagrams '*') $dg -Recurse -Force
}

# 4.5. данные сервера Battle.net для set-bnet-gateway.ps1
Copy-Item (Join-Path $root 'servers.json') $stage -Force
Copy-Item (Join-Path $root 'bot_characters.json') $stage -Force

# 5. bwheadless (патченный, поддерживает --slots/--minplayers) — обязателен для матчей
if (-not $BwHeadless) { $BwHeadless = Join-Path $root 'vendor\bwheadless\bwheadless.exe' }
if (-not (Test-Path $BwHeadless)) { throw "нет патченного bwheadless: $BwHeadless" }
$dir = Join-Path $stage 'tools\bwheadless'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
Copy-Item $BwHeadless $dir -Force

# 6. Короткая инструкция
$readme = @'
AIBWArena — AI Brood War Arena
==============================

Запуск: AIBWArena.bat (меню). Один клик PLAY.bat — сразу игра против ZergBotEasy (Zerg).

StarCraft в архив не входит: нужна установленная StarCraft 1.16.1
(папка игры задаётся в game_dir.txt или переменной SC_GAME_DIR).

Режимы:
  1 - ИИ — учить бота (LLM-тренер / мост / характеры)
  2 - Сетевая игра (4 варианта)
  3 - Просто поиграть (локально)
  4 - Диагностика / установка

Свой бот: 32-битная DLL в <игра>\bwapi-data\AI\.
Боты уже в архиве — папка bots\; положите её DLL в <игра>\bwapi-data\AI\ (install.bat делает это сам).
Свой ИИ: клиент на 127.0.0.1:7777, пример — tools/bridge_client.py.

Проверка: arena.exe status, arena.exe help.
'@
Set-Content -LiteralPath (Join-Path $stage 'README.txt') -Value $readme -Encoding utf8

# 7. Архив
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zip -CompressionLevel Optimal
$size = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Host "готово: $zip ($size МБ)"
