# AIBWArena — установка с нуля.
#
#   install.bat                       (двойной клик; или: powershell -ExecutionPolicy Bypass -File tools\install.ps1)
#   install.bat -GameDir "D:\Games\Starcraft"   — использовать уже установленную игру
#   install.bat -GameUrl "https://disk.yandex.ru/d/..." -GameArchivePassword ... — скачать игру
#   install.bat -GameCode "<base64>" -GameArchivePassword ... — то же, ссылка в base64 из статьи
#   install.bat -SkipFfmpeg            — без ffmpeg (трансляция не нужна)
#   install.bat -Dir "D:\AIBWArena"    — куда ставить арену
#
# Что делает:
#   1) StarCraft: Brood War 1.16.1 (минимальная сборка), если не задана своя игра;
#   2) BWAPI 4.4.0: bwapi-data -> игра, Chaoslauncher -> tools\Chaoslauncher, include -> <Dir>\include;
#   3) ffmpeg -> tools\ffmpeg; bwheadless (патченный) — из архива/vendor -> tools\bwheadless;
#   4) AIBWArena: релиз с GitHub (или локальная сборка, если запущено из репозитория);
#   5) game_dir.txt и запуск AIBWArena.bat в конце.

param(
    [string]$Dir = '',
    [string]$GameDir = '',
    [string]$GameCode = '',
    [string]$GameUrl = '',
    [string]$GameSha256 = '',
    [string]$GameArchivePassword = '',
    [string]$Repo = 'webxed/AIBWArena',
    [switch]$SkipFfmpeg,
    [switch]$NoLaunch
)

$ErrorActionPreference = 'Stop'
# PS 5.1: с индикатором прогресса Invoke-WebRequest качает в разы медленнее (ffmpeg.zip висел минутами)
$ProgressPreference = 'SilentlyContinue'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

if (-not $Dir) { $Dir = Join-Path $env:LOCALAPPDATA 'AIBWArena' }
$Dir = [System.IO.Path]::GetFullPath($Dir)
$cache = Join-Path $Dir 'cache'
New-Item -ItemType Directory -Force -Path $Dir, $cache, (Join-Path $Dir 'tools'), (Join-Path $Dir 'tools\bwheadless') | Out-Null

$urlBwapi  = 'https://github.com/bwapi/bwapi/releases/download/v4.4.0/BWAPI.7z'
$urlFfmpeg = 'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip'

$script:repoRoot = Split-Path -Parent $PSScriptRoot

function Get-RemoteFile([string]$url, [string]$out) {
    if (Test-Path $out) {
        Write-Host "  уже скачано: $([System.IO.Path]::GetFileName($out))"
        return
    }
    Write-Host "  качаю: $url"
    Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
}

function Expand-ZipFile([string]$zip, [string]$dest) {
    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    Expand-Archive -Path $zip -DestinationPath $dest -Force
}

function Expand-7zFile([string]$arc, [string]$dest, [string]$password = '') {
    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    if (-not (Test-Path -LiteralPath $arc)) { throw "нет файла $arc" }
    # Кандидаты: системный bsdtar (System32) -> 7z/7za/7zr в PATH -> 7zr рядом -> tar из PATH.
    # tar.exe из Git/MSYS — GNU tar, 7z он не знает; поэтому сначала System32.
    $cands = @()
    $sysTar = Join-Path $env:SystemRoot 'System32\tar.exe'
    if (Test-Path -LiteralPath $sysTar) { $cands += @{ exe = $sysTar; kind = 'tar' } }
    foreach ($n in '7z.exe', '7za.exe', '7zr.exe') {
        $c = Get-Command $n -ErrorAction SilentlyContinue
        if ($c) { $cands += @{ exe = $c.Source; kind = '7z' } }
    }
    $kitZip = Join-Path (Split-Path -Parent $PSScriptRoot) 'tools\7zip\7z.exe'
    if (Test-Path -LiteralPath $kitZip) { $cands += @{ exe = $kitZip; kind = '7z' } }
    $kit7 = Join-Path (Split-Path -Parent $PSScriptRoot) 'tools\7zr.exe'
    if (Test-Path -LiteralPath $kit7) { $cands += @{ exe = $kit7; kind = '7z' } }
    $vend7 = Join-Path (Split-Path -Parent $PSScriptRoot) 'vendor\7zip\7zr.exe'
    if (Test-Path -LiteralPath $vend7) { $cands += @{ exe = $vend7; kind = '7z' } }
    $ct = Get-Command tar.exe -ErrorAction SilentlyContinue
    if ($ct) { $cands += @{ exe = $ct.Source; kind = 'tar' } }

    $errs = @()
    foreach ($cand in $cands) {
        try {
            if ($cand.kind -eq 'tar') {
                if ($password) { continue }
                & $cand.exe -xf $arc -C $dest 2>&1 | Out-Null
            } else {
                $xa = @('x', $arc, "-o$dest", '-y')
                if ($password) { $xa += "-p$password" }
                & $cand.exe @xa 2>&1 | Out-Null
            }
            $rc = $LASTEXITCODE
            $any = Get-ChildItem -LiteralPath $dest -Force -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($rc -eq 0 -and $any) {
                Write-Host ("  распаковано: " + [IO.Path]::GetFileName($cand.exe))
                return
            }
            $errs += ("$($cand.exe): код $rc")
        } catch {
            $errs += ("$($cand.exe): " + $_.Exception.Message)
        }
    }
    $sz = 0
    try { $sz = (Get-Item -LiteralPath $arc).Length } catch {}
    throw ("не смог распаковать $arc (размер $sz). Пробовал: " + ($errs -join '; ') + ". Если файл не того размера — удалите его и повторите установку.")
}
function Find-FileDeep([string]$root, [string]$name) {
    if (-not (Test-Path $root)) { return $null }
    $hit = Get-ChildItem $root -Recurse -File -Filter $name -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($hit) { return $hit.FullName }
    return $null
}

function Find-DirDeep([string]$root, [string]$name) {
    if (-not (Test-Path $root)) { return $null }
    $hit = Get-ChildItem $root -Recurse -Directory -Filter $name -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($hit) { return $hit.FullName }
    return $null
}

Write-Host "AIBWArena: установка в $Dir"

# ----------------------------------------------------------------------------
# 1. Игра
# ----------------------------------------------------------------------------
if ($GameDir) {
    $GameDir = [System.IO.Path]::GetFullPath($GameDir)
    if (-not (Test-Path (Join-Path $GameDir 'StarCraft.exe'))) {
        throw "В $GameDir нет StarCraft.exe — укажите папку установленной StarCraft 1.16.1"
    }
    Write-Host "1. Игра: используем $GameDir"
} else {
    $autoExe = Join-Path $Dir 'game\StarCraft.exe'
    if (Test-Path -LiteralPath $autoExe) {
        $GameDir = Split-Path -Parent $autoExe
        Write-Host "1. Игра: своя копия — $GameDir"
    } elseif ($GameUrl -or $GameCode) {
        if (-not $GameUrl) {
            try {
                $b64 = $GameCode.Trim().Replace('-', '+').Replace('_', '/')
                $b64 = $b64.PadRight($b64.Length + ((4 - $b64.Length % 4) % 4), '=')
                $GameUrl = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b64))
            } catch { throw 'GameCode: не удалось декодировать Base64 из статьи.' }
            if ($GameUrl -notmatch '^https?://') { throw 'GameCode: после декодирования Base64 получилась не http(s)-ссылка.' }
            Write-Host '1. Игра: код из статьи раскодирован (Base64)'
        }
        $hu = [Uri]$GameUrl
        $href = $GameUrl
        $aname = ''
        if ($hu.Host -match '(?i)(^|\.)disk\.yandex\.|^yadi\.sk$') {
            $pk = [Uri]::EscapeDataString($GameUrl)
            $api = 'https://cloud-api.yandex.net/v1/disk/public/resources'
            $yh = @{ 'User-Agent' = 'AIBWArena-installer' }
            $meta = Invoke-RestMethod -Uri ($api + '?public_key=' + $pk) -UseBasicParsing -Headers $yh
            if ($meta.type -ne 'file') { throw 'Ссылка Яндекс.Диска должна вести на файл архива, а не на папку.' }
            $aname = [string]$meta.name
            if (-not $GameSha256 -and $meta.sha256) { $GameSha256 = [string]$meta.sha256 }
            $dl = Invoke-RestMethod -Uri ($api + '/download?public_key=' + $pk) -UseBasicParsing -Headers $yh
            if (-not $dl.href) { throw 'Яндекс.Диск не выдал временную ссылку на скачивание.' }
            $href = [string]$dl.href
            Write-Host ("1. Игра: Яндекс.Диск — " + $aname + " (" + [math]::Round([double]$meta.size / 1MB, 1) + " МБ)")
        } else {
            $aname = [IO.Path]::GetFileName($hu.AbsolutePath)
            Write-Host "1. Игра: скачиваю по -GameUrl"
        }
        if (-not $aname) { throw 'Не удалось определить имя архива игры из ссылки — укажите прямую ссылку на файл.' }
        $garc = Join-Path $cache ([IO.Path]::GetFileName($aname))
        if (-not (Test-Path -LiteralPath $garc)) {
            Invoke-WebRequest -Uri $href -OutFile $garc -UseBasicParsing -Headers @{ 'User-Agent' = 'AIBWArena-installer' }
        }
        if ($GameSha256) {
            $got = (Get-FileHash -LiteralPath $garc -Algorithm SHA256).Hash
            if ($got -ne $GameSha256.ToUpperInvariant()) { throw ("SHA256 архива игры не совпал: " + $got) }
            Write-Host "  SHA256 архива игры совпал"
        }
        $gx = Join-Path $cache 'game-extract'
        if ($garc -match '\.zip$') {
            if (Test-Path $gx) { Remove-Item $gx -Recurse -Force }
            New-Item -ItemType Directory -Force -Path $gx | Out-Null
            Expand-Archive -Path $garc -DestinationPath $gx -Force
        } else {
            Expand-7zFile $garc $gx $GameArchivePassword
        }
        $gexe = Find-FileDeep $gx 'StarCraft.exe'
        if (-not $gexe) { throw "В архиве игры не найден StarCraft.exe (если архив с паролем — укажите -GameArchivePassword)." }
        $gsrc = Split-Path -Parent $gexe
        $gdst = Join-Path $Dir 'game'
        New-Item -ItemType Directory -Force -Path $gdst | Out-Null
        Copy-Item (Join-Path $gsrc '*') $gdst -Recurse -Force
        if (-not (Test-Path (Join-Path $gdst 'StarCraft.exe'))) { throw "Не удалось скопировать игру в $gdst" }
        $GameDir = $gdst
        Write-Host "  игра установлена в $GameDir"
    } else {
        throw "StarCraft: Brood War 1.16.1 не найдена. Нужна своя лицензионная копия: положите игру в <Dir>\game\ (StarCraft.exe), укажите -GameDir ""путь"" или публичную ссылку -GameUrl / -GameCode (Яндекс.Диск или прямой файл)."
    }
}
if (-not (Test-Path (Join-Path $GameDir 'bwapi-data'))) {
    New-Item -ItemType Directory -Force -Path (Join-Path $GameDir 'bwapi-data') | Out-Null
}

# ----------------------------------------------------------------------------
# 2. BWAPI 4.4.0
# ----------------------------------------------------------------------------
Write-Host "2. BWAPI 4.4.0"
$bwapiArc = Join-Path $cache 'BWAPI.7z'
Get-RemoteFile $urlBwapi $bwapiArc
$bwapiDir = Join-Path $cache 'bwapi'
if (-not (Test-Path (Join-Path $bwapiDir 'Release_Binary'))) {
    Expand-7zFile $bwapiArc $bwapiDir
}
$bwDataSrc = Find-DirDeep $bwapiDir 'bwapi-data'
if (-not $bwDataSrc) { throw "Не нашёл в BWAPI.7z папку bwapi-data" }
$starDir = Split-Path -Parent $bwDataSrc
Copy-Item (Join-Path $bwDataSrc '*') (Join-Path $GameDir 'bwapi-data') -Recurse -Force
$snp = Join-Path $starDir 'SNP_DirectIP.snp'
if (Test-Path $snp) { Copy-Item $snp $GameDir -Force }
$bwapiRoot = Split-Path -Parent $starDir
$chaosSrc = Join-Path $bwapiRoot 'Chaoslauncher'
if (Test-Path $chaosSrc) {
    $chaosDst = Join-Path $Dir 'tools\Chaoslauncher'
    if (Test-Path $chaosDst) { Remove-Item $chaosDst -Recurse -Force }
    Copy-Item $chaosSrc $chaosDst -Recurse -Force
    Write-Host "  Chaoslauncher -> $chaosDst"
}
$incSrc = Join-Path $bwapiRoot 'include'
if (Test-Path $incSrc) {
    Copy-Item $incSrc (Join-Path $Dir 'include') -Recurse -Force
}

# ----------------------------------------------------------------------------
# 3. ffmpeg (bwheadless — патченный — приходит с архивом AIBWArena)
# ----------------------------------------------------------------------------
Write-Host "3. ffmpeg"

if (-not $SkipFfmpeg) {
    $ffZip = Join-Path $cache 'ffmpeg.zip'
    Get-RemoteFile $urlFfmpeg $ffZip
    $ffStage = Join-Path $cache 'ffmpeg'
    Expand-ZipFile $ffZip $ffStage
    $ffExe = Find-FileDeep $ffStage 'ffmpeg.exe'
    if ($ffExe) {
        $ffBin = Split-Path -Parent $ffExe
        $ffDst = Join-Path $Dir 'tools\ffmpeg'
        New-Item -ItemType Directory -Force -Path $ffDst | Out-Null
        foreach ($n in 'ffmpeg.exe', 'ffplay.exe', 'ffprobe.exe') {
            $src = Join-Path $ffBin $n
            if (Test-Path $src) { Copy-Item $src $ffDst -Force }
        }
        Write-Host "  ffmpeg -> $ffDst"
    }
}

# ----------------------------------------------------------------------------
# 4. AIBWArena: релиз с GitHub, иначе локальная сборка/исходники
# ----------------------------------------------------------------------------
Write-Host "4. AIBWArena"
$installed = $false
try {
    $release = Invoke-RestMethod -Uri "https://api.github.com/repos/$Repo/releases/latest" `
        -Headers @{ 'User-Agent' = 'AIBWArena-installer' } -UseBasicParsing
    $asset = $release.assets | Where-Object { $_.name -like '*.zip' } | Select-Object -First 1
    if (-not $asset) { throw 'в последнем релизе нет zip-ассета' }
    $relZip = Join-Path $cache $asset.name
    Get-RemoteFile $asset.browser_download_url $relZip
    Expand-Archive -Path $relZip -DestinationPath $Dir -Force
    $installed = $true
    Write-Host "  установлен релиз $($release.tag_name): $($asset.name)"
} catch {
    Write-Host "  релиз с GitHub не скачан ($($_.Exception.Message))"
}
if (-not $installed) {
    $kitExe = Join-Path $script:repoRoot 'arena.exe'
    if (Test-Path $kitExe) {
        # install.ps1 запущен из готового комплекта (архива), а не из репозитория:
        # берём arena.exe/ботов/tools прямо из него, не дожидаясь GitHub-релиза.
        if ((Resolve-Path $script:repoRoot).Path -ne (Resolve-Path $Dir).Path) {
            foreach ($it in Get-ChildItem -LiteralPath $script:repoRoot -Force) {
                if ($it.Name -in @('game', 'cache', 'matches')) { continue }
                if ($it.PSIsContainer) {
                    $dstDir = Join-Path $Dir $it.Name
                    New-Item -ItemType Directory -Force -Path $dstDir | Out-Null
                    & robocopy.exe $it.FullName $dstDir /E /NFL /NDL /NJH /NJS /NP | Out-Null
                } else {
                    Copy-Item -LiteralPath $it.FullName -Destination $Dir -Force
                }
            }
        }
        $installed = $true
        Write-Host '  использована локальная поставка из комплекта'
    }
}
if (-not $installed) {
    $localRel = Join-Path $script:repoRoot 'arena\target\release\arena.exe'
    if (Test-Path $localRel) {
        $relDir = Split-Path -Parent $localRel
        foreach ($n in 'arena.exe', 'arena-win.exe', 'ai-client.exe') {
            $src = Join-Path $relDir $n
            if (Test-Path $src) { Copy-Item $src $Dir -Force }
        }
        foreach ($sub in 'launcher', 'tools', 'docs') {
            $src = Join-Path $script:repoRoot $sub
            if (Test-Path $src) {
                $dst = Join-Path $Dir $sub
                if ($sub -eq 'launcher') { $dst = $Dir }  # .bat кладём в корень
                New-Item -ItemType Directory -Force -Path $dst | Out-Null
                Copy-Item (Join-Path $src '*') $dst -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
        $srvCfg = Join-Path $script:repoRoot 'servers.json'
        if (Test-Path $srvCfg) { Copy-Item $srvCfg (Join-Path $Dir 'servers.json') -Force }        $charsCfg = Join-Path $script:repoRoot 'bot_characters.json'
        if (Test-Path $charsCfg) { Copy-Item $charsCfg (Join-Path $Dir 'bot_characters.json') -Force }

        $bwhDir = Join-Path $Dir 'tools\bwheadless'
        New-Item -ItemType Directory -Force -Path $bwhDir | Out-Null
        $vendBwh = Join-Path $script:repoRoot 'vendor\bwheadless\bwheadless.exe'
        if (Test-Path $vendBwh) { Copy-Item $vendBwh $bwhDir -Force }
        $botBuild = Join-Path $script:repoRoot 'bots\Release'
        if (Test-Path $botBuild) {
            $botDst = Join-Path $Dir 'bots'
            New-Item -ItemType Directory -Force -Path $botDst | Out-Null
            Copy-Item (Join-Path $botBuild '*.dll') $botDst -Force
            $oldBot = Join-Path $botDst 'ExampleAIModule.dll'
            if (Test-Path $oldBot) { Move-Item $oldBot (Join-Path $botDst 'ArenaBot.dll') -Force }
        }
        Write-Host "  использована локальная сборка из репозитория"
    } else {
        Write-Host "  ВНИМАНИЕ: готовый релиз не опубликован. Скачайте архив AIBWArena"
        Write-Host "  вручную и распакуйте в $Dir (или соберите: cd arena; cargo build --release)."
    }
}

$bwhPath = Join-Path $Dir 'tools\bwheadless\bwheadless.exe'
if (-not (Test-Path $bwhPath)) {
    Write-Host "  ВНИМАНИЕ: нет tools\bwheadless\bwheadless.exe — матчи без окон не заработают."
}

# ----------------------------------------------------------------------------
# 4.5. Боты: DLL -> <игра>\bwapi-data\AI
# ----------------------------------------------------------------------------
$aiDir = Join-Path $GameDir 'bwapi-data\AI'
New-Item -ItemType Directory -Force -Path $aiDir, (Join-Path $GameDir 'bwapi-data\results') | Out-Null
$botSrc = Join-Path $Dir 'bots'
if (Test-Path $botSrc) {
    $botCount = (Get-ChildItem $botSrc -Filter '*.dll' -File | Measure-Object).Count
    Copy-Item (Join-Path $botSrc '*.dll') $aiDir -Force
    Write-Host "  боты: $botCount DLL -> $aiDir"
} else {
    Write-Host "  ВНИМАНИЕ: в поставке нет папки bots (DLL ботов) — режимы с ботами не заработают."
}

# ----------------------------------------------------------------------------
# 5. Настройка и финиш
# ----------------------------------------------------------------------------
Set-Content -LiteralPath (Join-Path $Dir 'game_dir.txt') -Value $GameDir -Encoding ascii
Write-Host "5. Готово."
Write-Host "   Игра:   $GameDir"
Write-Host "   Арена:  $Dir"
Write-Host "   Запуск: $(Join-Path $Dir 'AIBWArena.bat') (или PLAY.bat — сразу бой с простым ботом)"
if (-not $NoLaunch -and (Test-Path (Join-Path $Dir 'AIBWArena.bat'))) {
    $ans = Read-Host "Запустить AIBWArena сейчас? [Y/n]"
    if ($ans -notmatch '^[nNнН]') {
        & (Join-Path $Dir 'AIBWArena.bat')
    }
}
