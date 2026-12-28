# Сводка по рубиловам: читает отчёты ffa-*.md и строит таблицу.
#
#   pwsh -File ffa_stats.ps1

param(
    [string]$Dir = '',
    [string]$Results = 'C:\Program Files (x86)\Starcraft\bwapi-data\results',
    [string]$Out = ''
)

$root = Split-Path -Parent $PSScriptRoot
if (-not $Dir) { $Dir = Join-Path $root 'matches' }
if (-not $Out) { $Out = Join-Path $Dir 'ffa-summary.md' }

$reports = Get-ChildItem $Dir -Filter 'ffa-*.md' | Sort-Object LastWriteTime
if (-not $reports) {
    'отчётов нет'
    exit 1
}

$rows = @()
foreach ($report in $reports) {
    $text = Get-Content $report.FullName
    $winner = 'не определён'
    $duration = 0
    $map = ''
    $w = $text | Select-String '^- победитель: (.*)$' | Select-Object -First 1
    if ($w) { $winner = $w.Matches[0].Groups[1].Value.Trim() }
    $d = $text | Select-String '^- длительность: (\d+) с' | Select-Object -First 1
    if ($d) { $duration = [int]$d.Matches[0].Groups[1].Value }
    $m = $text | Select-String '^- карта: (.*)$' | Select-Object -First 1
    if ($m) { $map = $m.Matches[0].Groups[1].Value.Trim() }

    $rows += [pscustomobject]@{
        Время      = $report.LastWriteTime.ToString('HH:mm')
        Карта      = (Split-Path $map -Leaf)
        Победитель = $winner
        'Секунд'   = $duration
    }
}

$rows | Format-Table -AutoSize

$wins = $rows | Where-Object { $_.Победитель -ne 'не определён' } | Group-Object Победитель | Sort-Object Count -Descending
$timeouts = ($rows | Where-Object { $_.Победитель -eq 'не определён' }).Count
$avg = ($rows | Measure-Object 'Секунд' -Average).Average

$lines = @()
$lines += '# Сводка рубилов'
$lines += ''
$lines += "Матчей: $($rows.Count), средняя длительность: $([math]::Round($avg)) с, без победителя: $timeouts"
$lines += ''
$lines += '| Победитель | Побед |'
$lines += '| --- | --- |'
foreach ($group in $wins) {
    $lines += "| $($group.Name) | $($group.Count) |"
}
if ($wins.Count -eq 0) {
    $lines += '| — | 0 |'
}
$lines += ''
$lines += '| Время | Карта | Победитель | Секунд |'
$lines += '| --- | --- | --- | --- |'
foreach ($row in $rows) {
    $lines += "| $($row.Время) | $($row.Карта) | $($row.Победитель) | $($row.'Секунд') |"
}
$lines | Set-Content -LiteralPath $Out -Encoding utf8

Write-Host ''
Write-Host "побед: $($wins.Count) видов, без победителя: $timeouts"
Write-Host "сводка: $Out"



