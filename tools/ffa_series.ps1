# Серия рубилов: гоняет матчи четырёх ботов и собирает статистику.
#
#   pwsh -File ffa_series.ps1 -Matches 5
#
# Результат: matches\ffa-stats.csv и сводка в консоли.

param(
    [int]$Count = 5,
    [string]$Map = 'maps\(4)Blood Bath.scm',
    [int]$Timeout = 6,
    [string]$Arena = '',
    [string]$Results = 'C:\Program Files (x86)\Starcraft\bwapi-data\results',
    [string]$OutDir = ''
)

$root = Split-Path -Parent $PSScriptRoot
if (-not $Arena) {
    $Arena = Join-Path $root 'arena.exe'
    if (-not (Test-Path $Arena)) { $Arena = Join-Path $root 'arena\target\release\arena.exe' }
}
if (-not $OutDir) { $OutDir = Join-Path $root 'matches' }

$ErrorActionPreference = 'Stop'
if (-not $env:SC_GAME_DIR) { $env:SC_GAME_DIR = 'C:\Program Files (x86)\Starcraft' }
if (-not $env:SC_LAUNCHER) { $env:SC_LAUNCHER = 'C:\Program Files (x86)\Chaoslauncher\Chaoslauncher - MultiInstance.exe' }
Remove-Item Env:SC_KEEP -ErrorAction SilentlyContinue

$csv = Join-Path $OutDir 'ffa-stats.csv'
if (-not (Test-Path $csv)) {
    'match,map,winner,duration_s,zerg_workers,zerg_army,protoss_workers,protoss_army,arena_workers,arena_army,rush_workers,rush_army' |
        Set-Content -LiteralPath $csv -Encoding utf8
}

function Get-Stat([string]$name, [string]$key) {
    $path = Join-Path $Results "status_$name.txt"
    if (-not (Test-Path $path)) { return 0 }
    $line = Get-Content $path -ErrorAction SilentlyContinue | Select-String "^$key=" | Select-Object -First 1
    if (-not $line) { return 0 }
    return [int]($line.Line -replace "^$key=", '')
}

$rows = @()
for ($i = 1; $i -le $Count; $i++) {
    Write-Host "=== матч $i из $Count ==="
    & $Arena ffa --map $Map --windows 0 --timeout $Timeout 2>&1 |
        Where-Object { $_ -match 'победитель|отчёт' } |
        ForEach-Object { Write-Host "   $_" }

    $report = Get-ChildItem $OutDir -Filter 'ffa-*.md' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    $winner = 'не определён'
    $duration = 0
    if ($report) {
        $lines = Get-Content $report.FullName
        $w = $lines | Select-String '^- победитель: (.*)$' | Select-Object -First 1
        if ($w) { $winner = $w.Matches[0].Groups[1].Value.Trim() }
        $d = $lines | Select-String '^- длительность: (\d+) с' | Select-Object -First 1
        if ($d) { $duration = [int]$d.Matches[0].Groups[1].Value }
    }

    $row = [pscustomobject]@{
        match            = $i
        map              = $Map
        winner           = $winner
        duration_s       = $duration
        zerg_workers     = (Get-Stat 'zerg' 'workers')
        zerg_army        = (Get-Stat 'zerg' 'army')
        protoss_workers  = (Get-Stat 'protoss' 'workers')
        protoss_army     = (Get-Stat 'protoss' 'army')
        arena_workers    = (Get-Stat 'arena' 'workers')
        arena_army       = (Get-Stat 'arena' 'army')
        rush_workers     = (Get-Stat 'rush' 'workers')
        rush_army        = (Get-Stat 'rush' 'army')
    }
    $rows += $row
    ($row.PSObject.Properties.Value -join ',') | Add-Content -LiteralPath $csv -Encoding utf8
    Write-Host ("   победитель: {0}, {1} с" -f $row.winner, $row.duration_s)
}

Write-Host ''
Write-Host '=== сводка ==='
$rows | Format-Table -AutoSize

$byWinner = $rows | Group-Object winner | Sort-Object Count -Descending
Write-Host 'победы:'
$byWinner | ForEach-Object { '   {0}: {1}' -f $_.Name, $_.Count }

$avg = ($rows | Measure-Object duration_s -Average).Average
'средняя длительность: {0:N0} с' -f $avg
'таблица: {0}' -f $csv




