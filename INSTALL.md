# Установка и сборка AIBWArena

## Что нужно

| Компонент | Зачем | Где взять |
| --- | --- | --- |
| Windows 10/11 (x64) | целевая платформа | — |
| StarCraft: Brood War **1.16.1** | сама игра | своя лицензионная копия (нужна именно 1.16.1, под неё BWAPI 4.4.0); ссылок на скачивание здесь нет — проект игру не распространяет |
| BWAPI **4.4.0** | API для ботов (32-бит) | github.com/bwapi/bwapi (релиз 4.4.0) |
| Chaoslauncher | запуск с инжектором BWAPI (оконные режимы) | github.com/MasterOfChaos/Chaoslauncher (собрать/взять самому; в архивы проекта не входит) |
| `bwheadless` | игра без окон (headless-матчи) | уже в поставке: `vendor/bwheadless` (патченный, CC0) |
| Rust (stable) | сборка движка | rustup.rs |
| MSBuild / VS 2022 Build Tools (v143, Win32) | сборка DLL-ботов | visualstudio.microsoft.com |
| ffmpeg / ffplay | захват и просмотр трансляции | ffmpeg.org |
| Python 3.10+ | инструменты `tools/*.py` (не обязателен) | python.org |

## 1. Движок

```powershell
cd arena
cargo build --release
```

На выходе: `arena/target/release/arena.exe`, `arena-win.exe`, `ai-client.exe`.

## 2. Переменные окружения

| Переменная | Значение по умолчанию | Что задаёт |
| --- | --- | --- |
| `SC_GAME_DIR` | `C:\Program Files (x86)\Starcraft` | папка игры |
| `SC_BWHEADLESS` | `tools\bwheadless\bwheadless.exe` | путь к bwheadless |
| `SC_LAUNCHER` | `C:\Program Files (x86)\Chaoslauncher\Chaoslauncher - MultiInstance.exe` | Chaoslauncher |
| `SC_RUN_DIR` | `matches` (относительно cwd) | куда пишутся отчёты |
| `ARENA_EXE` | `arena.exe` в корне или `arena\target\release\arena.exe` | движок для `tools/train_bot.py` |
| `ARENA_LLM_BASE` | `http://127.0.0.1:8090/v1` | OpenAI-совместимый сервер для инструментов LLM |
| `ARENA_MODEL` | `qwen4-35b-a3b-ud-iq4_xs` | имя модели для `tools/train_bot.py` |

Пример для PowerShell:

```powershell
$env:SC_GAME_DIR   = 'C:\Program Files (x86)\Starcraft'
$env:SC_BWHEADLESS = 'C:\tools\bwheadless\bwheadless.exe'
$env:SC_LAUNCHER   = 'C:\Program Files (x86)\Chaoslauncher\Chaoslauncher - MultiInstance.exe'
```

## 3. BWAPI и инжектор в игре

Chaoslauncher: исходники — https://github.com/MasterOfChaos/Chaoslauncher
(MasterOfChaos, v0.5.3; в репозитории нет лицензии, поэтому в наш архив он не
кладётся). Нужны `Chaoslauncher - MultiInstance.exe` и плагины
`BWAPI 4.4.0 Injector [RELEASE]`, `W-MODE 1.02`. WBAPI-заголовки — из релиза
BWAPI 4.4.0 (LGPL-3.0).

- Скопируйте файлы BWAPI 4.4.0 в `SC_GAME_DIR\bwapi-data\` (включая `BWAPI.dll` и `bwapi.ini`).
- В Chaoslauncher включите плагины `BWAPI 4.4.0 Injector [RELEASE]` и `W-MODE 1.02`.
- В `bwapi.ini` раздел `[ai]` должен содержать **полные относительные пути**
  `bwapi-data/AI/<Bot>.dll` (короткое имя даёт `<Nothing>`).
- Для арены желательно `speed_override` (например, 12 — ускорение игры).

## 4. Боты (DLL, Win32)

Проекты — `bots/*.vcxproj` (Release | Win32 | **v143**). Им нужны две папки из
поставки BWAPI 4.4.0 (`BWAPI.7z`, `Release_Binary`), положенные в корень
репозитория рядом с `bots/`: `include/` (заголовки, `..\include`) и `BWAPILIB/`
(проект библиотеки, `..\BWAPILIB\BWAPILIB.vcxproj`). В репозитории их нет (`.gitignore`).

`BWAPILIB.vcxproj` из пакета BWAPI пока использует старый toolset `v141_xp` —
поэтому в командах ниже передаётся `/p:PlatformToolset=v143`: он переопределяет
набор инструментов и для подключённого проекта BWAPILIB.

```powershell
msbuild bots\ZergBot.vcxproj /p:Configuration=Release /p:Platform=Win32 /p:PlatformToolset=v143
msbuild bots\ProtossBot.vcxproj /p:Configuration=Release /p:Platform=Win32 /p:PlatformToolset=v143
msbuild bots\ExampleAIModule.vcxproj /p:Configuration=Release /p:Platform=Win32 /p:PlatformToolset=v143
msbuild bots\RushBot.vcxproj /p:Configuration=Release /p:Platform=Win32 /p:PlatformToolset=v143
msbuild bots\ZergBotEasy.vcxproj /p:Configuration=Release /p:Platform=Win32 /p:PlatformToolset=v143
msbuild bots\RefBot.vcxproj /p:Configuration=Release /p:Platform=Win32 /p:PlatformToolset=v143
msbuild bots\IdleBot.vcxproj /p:Configuration=Release /p:Platform=Win32 /p:PlatformToolset=v143
msbuild bots\BridgeBot.vcxproj /p:Configuration=Release /p:Platform=Win32 /p:PlatformToolset=v143
```

Готовые DLL — `bots\Release\*.dll`; положите их в `%SC_GAME_DIR%\bwapi-data\AI\`.
Примечание: `ExampleAIModule.dll` — это ArenaBot.dll, переименуйте при копировании.
Эти же DLL `tools\pack.ps1` кладёт в релизный zip (папка `bots\`), а `install.ps1`
копирует их в `<игра>\bwapi-data\AI\`.

Параметры ботов читаются из `bwapi-data\results\bot_params_<раса>.txt`
(`probe_cap`, `zealot_squad`, `cannons`, `gateways`, `supply_low`, `drone_cap`,
`ling_squad`, `hatchery_max`, `ling_cap`, `worker_cap`, `attack_squad`, `attack_frame`).

## Карты

Арена использует стандартные карты Brood War из вашей установки игры:
`SC_GAME_DIR\Maps\` (например `(2)Boxer.scm`, `(4)Blood Bath.scm`, `(5)Diablo.scm`).
Они не скачиваются отдельно и не входят в репозиторий — это файлы Blizzard,
которые ставятся вместе с игрой. В `arena` пути относительные (`maps\(4)Blood Bath.scm`).
Дополнительные карты кладутся в `Maps\` своей копии игры.

## 5. Проверка

```powershell
arena.exe status
arena.exe match --ai-a ZergBot.dll --race-a Zerg --ai-b ProtossBot.dll --race-b Protoss --timeout 8
arena.exe help
```

## 5.4. Консольные сценарии: AIBWArena.bat

Двойной щелчок по `AIBWArena.bat` в корне установки:
1. **ИИ — учить бота**: LLM-тренер (`train_bot.py` — нужны Python и локальный
   OpenAI-совместимый сервер, `ARENA_LLM_BASE`), свой ИИ через TCP-мост (`arena ai`),
   характеры ботов.
2. **Сетевая игра**: выбор расы (Терран/Зерг/Протосс/Случайно) → выбор шлюза
   (публичный/LAN из `servers.json`) → `arena bnet --host ...` открывает StarCraft
   на входе в наш Battle.net. Дальше — вход в аккаунт и ручной поиск соперника в лобби.
3. Просто поиграть локально (против бота / смотреть бой).
4. Диагностика / установка.
PowerShell 5.1, Python не нужен (кроме самого LLM-тренера и своего ИИ).

## 5.5. TUI и характеры ботов

`arena-tui.bat` (PowerShell 5.1: `tools\arena_tui.ps1`) — меню: статус, установка,
обновление, шлюз Battle.net, вход в Battle.net, характеры ботов, запуск игры.
Python не нужен. `-Status` — вывести статус и выйти.
Характеры: `bot_characters.json`; пишутся в `bwapi-data\results\bot_params_*.txt`.
Python-версия `tools\arena_tui.py` осталась для CLI: `--status`, `--apply BOT CHAR`.

## 5.5. Шлюз Battle.net (свой сервер)

Данные шлюза — `servers.json` в корне (`title`, `gateway` = `host[:port]`).
Настроить реестр: `powershell -NoProfile -ExecutionPolicy Bypass -File tools\set-bnet-gateway.ps1`
(данные берутся с raw GitHub, при неудаче — локальный `servers.json`; есть
`-DryRun`, `-Show`, `-Gateway`, `-Title`, `-Source`, `-Url`). Или пункт 8 меню `start.bat`.

## 6. Свой ИИ через мост

```powershell
python tools\bridge_client.py 7777       # слушает 127.0.0.1:7777
arena.exe ai --ai-a IdleBot.dll --timeout 8
```

Протокол: `docs/PROTOCOL-BRIDGE.md`.

## 7. Грабли

- Игра должна быть **1.16.1**; другие версии не подходят к BWAPI 4.4.0.
- Окну нужны `SC_LAUNCHER` и профили; два окна — два разных профиля (`arena`, `a2`, ...).
- `arena-win.exe` должен лежать рядом с `arena.exe` (он вызывает его по имени).
- `bwheadless` в поставке BWAPI по умолчанию может отсутствовать — путь задаётся `SC_BWHEADLESS`.
- Трансляция: ffmpeg `gdigrab` снимает с экрана; окна не должны перекрываться.




