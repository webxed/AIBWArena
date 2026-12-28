# Настраивает шлюз Battle.net в реестре из servers.json:
#   HKCU\Software\Battle.net\Configuration, значение "Battle.net Gateways" (REG_MULTI_SZ).
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\set-bnet-gateway.ps1
#   ... -Source path\to\servers.json       # взять локальный файл
#   ... -Url https://.../servers.json      # другой источник (по умолчанию raw GitHub)
#   ... -Gateway host:port -Title AIBWArena  # задать прямо, без файла
#   ... -DryRun                            # только показать, что будет записано
#   ... -Show                              # показать текущее значение реестра
#
# Без -Source сначала пробуем GitHub (raw.githubusercontent.com, ветка main),
# при неудаче — локальный servers.json рядом с репо/установкой (офлайн-комплект).
# Формат значения — как у arena bnet: 1001\0 01\0 host\0 1\0 title
# (reg.exe сам превращает \0 в разделители REG_MULTI_SZ).

param(
    [string]$Url = 'https://raw.githubusercontent.com/webxed/AIBWArena/main/servers.json',
    [string]$Source = '',
    [string]$Gateway = '',
    [string]$Title = '',
    [switch]$DryRun,
    [switch]$Show
)

$ErrorActionPreference = 'Stop'
$regKey = 'HKCU\Software\Battle.net\Configuration'
$regVal = 'Battle.net Gateways'

if ($Show) {
    & reg query $regKey /v $regVal
    exit $LASTEXITCODE
}

$cfg = $null
$from = ''

if ($Gateway) {
    $t = $Title
    if (-not $t) { $t = 'AIBWArena' }
    $cfg = [pscustomobject]@{ title = $t; gateway = $Gateway }
    $from = 'параметры командной строки'
} elseif ($Source) {
    $cfg = Get-Content -LiteralPath $Source -Raw -Encoding UTF8 | ConvertFrom-Json
    $from = $Source
} else {
    try {
        $ProgressPreference = 'SilentlyContinue'
        $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 15
        $cfg = $resp.Content | ConvertFrom-Json
        $from = $Url
    } catch {
        $local = Join-Path (Split-Path -Parent $PSScriptRoot) 'servers.json'
        if (-not (Test-Path $local)) {
            throw "Не удалось получить servers.json ($Url), и нет локального $local : $($_.Exception.Message)"
        }
        $cfg = Get-Content -LiteralPath $local -Raw -Encoding UTF8 | ConvertFrom-Json
        $from = $local
    }
}

$gw = [string]$cfg.gateway
$title = [string]$cfg.title
if (-not $title) { $title = 'AIBWArena' }
if (-not $gw) {
    throw 'В servers.json пустой gateway. Укажите host или host:port (например arena.example.org:6112) либо передайте -Gateway host:port.'
}
if ($gw -notmatch '^[A-Za-z0-9][A-Za-z0-9.\-]*(:\d{1,5})?$') {
    throw "Некорректный gateway: $gw (нужен host или host:port)"
}
if ($title -match '[\\\r\n]') {
    throw 'Некорректный title (нельзя обратный слэш и переводы строк)'
}

# Battle.net всегда ходит на 6112; в значении реестра порт не указывается.
$gwHost = $gw.Split(':' )[0]
$value = "1001\001\0${gwHost}\01\0${title}"

if ($DryRun) {
    Write-Host "источник: $from"
    Write-Host "будет записано: $regKey\$regVal = $value"
    exit 0
}

& reg add $regKey /v $regVal /t REG_MULTI_SZ /d $value /f | Out-Null
if ($LASTEXITCODE -ne 0) { throw "reg add вернул код $LASTEXITCODE" }
Write-Host "Battle.net: шлюз «$title» -> $gwHost (порт 6112)"
Write-Host "  источник: $from"
exit 0
