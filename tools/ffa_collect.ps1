# Сбор статистики рубилов: N матчей подряд, снимки статусов после каждого.
# Запускать отдельным процессом: start /b pwsh -File ffa_collect.ps1 -Count 3

param(
    [int]$Count = 3,
    [string]$Map = 'maps\(4)Blood Bath.scm',
    [int]$Timeout = 8,
    [string]$Arena = '',
    [string]$Results = 'C:\Program Files (x86)\Starcraft\bwapi-data\results',
    [string]$OutDir = ''
)

$root = Split-Path -Parent $PSScriptRoot
if (-not $Arena) {
    $Arena = Join-Path $root 'arena.exe'
    if (-not (Test-Path $Arena)) { $Arena = Join-Path $root 'arena\target\release\arena.exe' }
}
if (-not $OutDir) { $OutDir = Join-Path $root 'matches\ffa-stats' }

if (-not $env:SC_GAME_DIR) { $env:SC_GAME_DIR = 'C:\Program Files (x86)\Starcraft' }
if (-not $env:SC_LAUNCHER) { $env:SC_LAUNCHER = 'C:\Program Files (x86)\Chaoslauncher\Chaoslauncher - MultiInstance.exe' }
Remove-Item Env:SC_KEEP -ErrorAction SilentlyContinue

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$log = Join-Path $OutDir 'collect.log'

"=== сбор начат $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Add-Content -LiteralPath $log -Encoding utf8

for ($i = 1; $i -le $Count; $i++) {
    "матч $i из $Count" | Add-Content -LiteralPath $log -Encoding utf8
    & $Arena ffa --map $Map --windows 0 --timeout $Timeout 2>&1 |
        Where-Object { $_ -match 'победитель|отчёт' } |
        ForEach-Object { $_ | Add-Content -LiteralPath $log -Encoding utf8 }

    $dir = Join-Path $OutDir "match-$i"
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    Copy-Item (Join-Path $Results 'status_*.txt') $dir -ErrorAction SilentlyContinue
    Copy-Item (Join-Path $Results 'result_*.txt') $dir -ErrorAction SilentlyContinue
    $report = Get-ChildItem (Join-Path $root 'matches') -Filter 'ffa-*.md' |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($report) {
        $winner = (Get-Content $report.FullName | Select-String '^- победитель: (.*)$' |
            Select-Object -First 1).Matches[0].Groups[1].Value
        "  победитель: $winner" | Add-Content -LiteralPath $log -Encoding utf8
        Copy-Item $report.FullName $dir -ErrorAction SilentlyContinue
    }
}

"=== сбор завершён $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Add-Content -LiteralPath $log -Encoding utf8




