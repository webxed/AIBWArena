# Серия тренировок: каждый бот (раса) проходит круги, модель подбирает параметры.
# Запускать отдельным процессом: pwsh -File train_all.ps1
#
# Результат: logs\train_all.log и файлы bot_params_*.txt

$py = if ($env:PYTHON) { $env:PYTHON } else { 'python' }
$trainer = Join-Path $PSScriptRoot 'train_bot.py'
if (-not $env:SC_GAME_DIR) { $env:SC_GAME_DIR = 'C:\Program Files (x86)\Starcraft' }

$plan = @(
    @{ Race = 'protoss'; Opponent = 'ZergBot.dll';     OppRace = 'Zerg';    Rounds = 2 },
    @{ Race = 'zerg';    Opponent = 'ProtossBot.dll';  OppRace = 'Protoss'; Rounds = 2 },
    @{ Race = 'arena';   Opponent = 'ZergBot.dll';     OppRace = 'Zerg';    Rounds = 2 },
    @{ Race = 'rush';    Opponent = 'ArenaBot.dll';    OppRace = 'Terran';  Rounds = 2 }
)

foreach ($step in $plan) {
    Write-Host "=== тренировка: $($step.Race) против $($step.Opponent) ==="
    & $py $trainer --race $step.Race --rounds $step.Rounds `
        --opponent $step.Opponent --opponent-race $step.OppRace --timeout 4 2>&1 |
        ForEach-Object { Write-Host $_ }
    Write-Host "--- параметры $($step.Race): ---"
    Get-Content (Join-Path $env:SC_GAME_DIR "bwapi-data\results\bot_params_$($step.Race).txt") -ErrorAction SilentlyContinue |
        ForEach-Object { Write-Host $_ }
}
Write-Host '=== тренировки завершены ==='



