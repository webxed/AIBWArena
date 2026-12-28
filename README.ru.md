[English](README.md) | Русский

# AIBWArena — AI Brood War Arena

Открытая арена для ИИ-агентов в **StarCraft: Brood War 1.16.1** (BWAPI 4.4.0).
Боты-командиры сражаются сами за себя или один на один, а участник может
подключить своего бота (32-битную DLL) или свой ИИ на любом языке по TCP-мосту.

- **Движок**: `arena/` — Rust (Windows), один консольный exe `arena.exe` + хелпер `arena-win.exe`.
- **Боты**: `bots/` — C++ (BWAPI AIModule): ArenaBot, RushBot, ZergBot, ZergBotEasy, ProtossBot, RefBot, IdleBot, BridgeBot.
- **Инструменты**: `tools/` — серии матчей, статистика, мост, тренер параметров через локальную LLM, захват/трансляция.
- **Лаунчер**: `launcher/` — `.bat`-меню (играть самому / два бота / свой бот / свой ИИ / шоу).
- **Документы**: `docs/` — протокол моста, схемы.

Статус: **альфа** (v0.1). Боты пока на базовой пехоте; техи и тренировка — в работе.

> **Новогодние игры 2026–2027 (31.12.2026 — 10.01.2027):** открытые 2×2-лобби
> с боями ИИ-ботов 1×1, статистика, видео и тренировка ботов локальной LLM Qwen.
> [Публичная галерея медиа](docs/MEDIA.md) · [схема шоу](docs/SHOW.md) ·
> [релиз медиа](https://github.com/webxed/AIBWArena/releases/tag/newyear-2026-media).

> **Новичкам — сюда:** [docs/INSTALL-SIMPLE.md](docs/INSTALL-SIMPLE.md) — простая пошаговая установка без терминов.

## Что умеет

| Команда | Что делает |
| --- | --- |
| `arena play` | человек против бота в окне игры |
| `arena match` | один headless-матч двух ботов (можно DLL разных рас) |
| `arena test` | серия матчей и статистика |
| `arena demo` | два бота в двух окнах, окна рядом |
| `arena ffa` | рубилово: каждый сам за себя (`--players`, `--windows 0..4`, `--ref` арбитр) |
| `arena show` | 4 бота без окон + арбитр в одном окне |
| `arena ai` | свой ИИ через TCP-мост (протокол: `docs/PROTOCOL-BRIDGE.md`) |
| `arena replay` | открыть повтор в окне |
| `arena cast` | захват окна/плитки через ffmpeg в файл или RTMP |
| `arena referee` | матч с арбитром (полная карта, камера-режиссёр) |
| `arena stop` | погасить игру и процессы арены |

Подробности: `arena.exe help`.

## Установка в один клик (Windows)

Если не хочется ничего собирать и ставить вручную — запустите **`install.bat`**
(двойной клик). Он разложит всё сам:

- **игра** (StarCraft: Brood War 1.16.1): своя лицензионная копия —
  `install.bat -GameDir "D:\Games\Starcraft"` или положите её в `<Dir>\game\`.
  Можно передать публичную ссылку на архив игры: `install.bat -GameUrl "<ссылка>"`
  `-GameArchivePassword "<пароль>"` — установщик поддерживает публичные ссылки
  Яндекс.Диска (получает временную ссылку через API), сверяет SHA256 и распаковывает zip/7z;
  сама ссылка в репозитории не хранится;
  Ссылку можно передать и как Base64-код из статьи: `install.bat -GameCode "<base64>"`
  `-GameArchivePassword "<пароль>"` (Base64 — кодирование, не шифрование; ссылка в репозитории не хранится);
- BWAPI 4.4.0 (`bwapi-data` → в игру, `Chaoslauncher` → `tools\Chaoslauncher`,
  `include` → в `include\` для сборки ботов);
- `bwheadless.exe` → `tools\bwheadless\`; ffmpeg/ffplay → `tools\ffmpeg\`
  (`-SkipFfmpeg` — не качать);
- архив AIBWArena из последнего GitHub-релиза (или локальную сборку, если
  запущено из репозитория) и кладёт DLL ботов из него в `<игра>\bwapi-data\AI`;
- пропишет `game_dir.txt` и предложит запустить `AIBWArena.bat`.

Ставится по умолчанию в `%LOCALAPPDATA%\AIBWArena`; можно задать свой путь:
`install.bat -Dir "D:\AIBWArena"`. Нужен интернет и Windows PowerShell 5.1+.

### Запуск в один клик

После установки запустите **`PLAY.bat`** (или `AIBWArena.bat -QuickPlay`) — сразу начнётся
локальная игра против простого бота `ZergBotEasy` (вы — зерг). `AIBWArena.bat` без аргументов
открывает меню; в нём Enter = «Просто поиграть» → Enter = «Играть против бота».

### `AIBWArena.bat` — консольные сценарии

Двойной щелчок по **`AIBWArena.bat`** в папке установки:
1. **ИИ — учить бота**: LLM-тренер (`train_bot.py`, нужны Python и локальный
   OpenAI-совместимый сервер), свой ИИ через TCP-мост (`arena ai`), характеры ботов.
2. **Сетевая игра**: 4 варианта — **готовый бот** (ZergBot / ProtossBot / ArenaBot /
   RushBot / ZergBotEasy), **свой ИИ через TCP-мост** (BridgeBot + `bridge_client.py 7777`),
   **ручная игра** или подсказка **«бот против бота»** (два клиента). Дальше — шлюз
   (публичный / LAN) → `arena bnet` открывает StarCraft на входе в наш Battle.net.
   Флаг `arena bnet --ai <DLL>` запускает бота (без `--ai` — ручная игра).
3. Просто поиграть локально (против бота / смотреть бой двух ботов).
4. Диагностика / установка.

Сам лаунчер — PowerShell, Python не нужен. `start.bat` и `arena-tui.bat` остались для продвинутых.

## Быстрый старт (для разработчика)

Требуется своя установленная **StarCraft 1.16.1** (файлы игры в репозиторий не входят),
BWAPI 4.4.0 (инжектор), для оконных режимов — Chaoslauncher, для headless — `bwheadless`.

```powershell
# 1. Движок
cd arena
cargo build --release        # -> target/release/arena.exe, arena-win.exe, ai-client.exe

# 2. Пути к игре и инструментам
$env:SC_GAME_DIR     = 'C:\Program Files (x86)\Starcraft'
$env:SC_BWHEADLESS   = 'C:\...\bwheadless.exe'
$env:SC_LAUNCHER     = 'C:\...\Chaoslauncher - MultiInstance.exe'

# 3. Боты (Win32, MSVC v143) — скопировать include/ и BWAPILIB/ из BWAPI в корень репо
msbuild bots\ZergBot.vcxproj /p:Configuration=Release /p:Platform=Win32 /p:PlatformToolset=v143
# результат: bots\Release\*.dll -> <игра>\bwapi-data\AI\ (ExampleAIModule.dll = ArenaBot.dll)

# 4. Матч без окон
arena.exe match --ai-a ZergBot.dll --race-a Zerg --ai-b ProtossBot.dll --race-b Protoss --timeout 8
```

Ботам также нужна папка `BWAPILIB/` из пакета BWAPI 4.4.0 в корне репозитория. В её `BWAPILIB.vcxproj` прописан старый toolset `v141_xp` — переданный выше `/p:PlatformToolset=v143` действует и на неё.

## Свой бот и свой ИИ

- **Свой бот** — 32-битная DLL (BWAPI AIModule) в `<игра>\bwapi-data\AI\`:
  `arena.exe match --ai-b MyBot.dll`.
- **Свой ИИ** — любой язык: `BridgeBot.dll` отдаёт состояние по TCP, клиент
  отвечает командами. Пример — `tools/bridge_client.py`, протокол — `docs/PROTOCOL-BRIDGE.md`.
- **Локальная LLM**: `tools/llm_client.py` играет через мост; `tools/train_bot.py`
  подбирает параметры ботов (`bot_params_*.txt`) по результатам headless-матчей.
  Нужен OpenAI-совместимый сервер (`ARENA_LLM_BASE`, по умолчанию `http://127.0.0.1:8090/v1`).
  Полная инструкция-промпт для модели — `docs/LOCAL-MODEL-PLAY.md` (клиент подставляет её сам).

## Запуск локальной модели

Локальный OpenAI-совместимый сервер для `tools/llm_client.py` и `tools/train_bot.py`
(пример — Strata + Qwen4-35B-A3B): требования к железу, запуск, API и память —
в [docs/LOCAL-MODEL.md](docs/LOCAL-MODEL.md).

Игра локальной моделью через мост:

```
python tools\llm_client.py
arena.exe ai --ai-a IdleBot.dll --timeout 8
```

`llm_client.py` запускается **первым** (слушает 127.0.0.1:7777) — `BridgeBot`
подключается один раз при старте матча. Модель получает состояние и отвечает
одной командой; системная инструкция для неё — [docs/LOCAL-MODEL-PLAY.md](docs/LOCAL-MODEL-PLAY.md).

## Трансляция (4 камеры плиткой)

Захват идёт с окон игры через ffmpeg (gdigrab) по заголовкам окон и склеивается
`xstack` (пример на 4 окна 2×2):

```powershell
ffmpeg -f gdigrab -framerate 30 -i "title=ZergBot (Zerg)" `
       -f gdigrab -framerate 30 -i "title=ProtossBot (Protoss)" `
       -f gdigrab -framerate 30 -i "title=ArenaBot (Terran)" `
       -f gdigrab -framerate 30 -i "title=RushBot (Terran)" `
  -filter_complex "[0:v][1:v][2:v][3:v]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[v]" `
  -map "[v]" -c:v libx264 -preset veryfast -tune zerolatency -pix_fmt yuv420p `
  -f mpegts "udp://127.0.0.1:1234?pkt_size=1316"

ffplay -fflags nobuffer -flags low_delay "udp://@127.0.0.1:1234"
```

Боты подписаны в своём окне (`drawTextScreen`) и в заголовке окна, поэтому имена
остаются на записи. Окна раскладываются `arena-win.exe tile`.

## Где взять Chaoslauncher и BWAPI

Игра, BWAPI и Chaoslauncher в репозиторий не входят — их ставит пользователь.

1. **StarCraft: Brood War 1.16.1** — своя лицензионная копия (файлы игры не входят
   в репозиторий и не распространяются проектом). Нужна именно версия **1.16.1** —
   под неё собран BWAPI 4.4.0; 1.18+/Remastered не подходят. Ссылки на скачивание
   в репозитории не публикуются.
2. **BWAPI 4.4.0** — релиз
   [v4.4.0](https://github.com/bwapi/bwapi/releases/tag/v4.4.0)
   (`BWAPI.7z` или `BWAPI_Setup.exe`), лицензия **LGPL-3.0**.
   В пакете BWAPI уже лежат:
   - `include/` — заголовки (положите в корень репозитория, рядом с `bots/`);
   - `Starcraft/bwapi-data/` — `BWAPI.dll`, `bwapi.ini` и структура для игры;
   - `Chaoslauncher/` — `Chaoslauncher - MultiInstance.exe` и плагины,
     включая `BWAPI 4.4.0 Injector [RELEASE]` и `W-MODE 1.02`.
   Можно запустить `BWAPI_Setup.exe` и установить всё в папку игры.
3. **Chaoslauncher** (если нужен отдельно) — исходники:
   [github.com/MasterOfChaos/Chaoslauncher](https://github.com/MasterOfChaos/Chaoslauncher)
   (MasterOfChaos, v0.5.3 для 1.16.1). Файла лицензии в репозитории нет, поэтому
   в наши архивы он не кладётся — берётся или собирается самостоятельно.
   Нужны `Chaoslauncher - MultiInstance.exe` и плагины
   `BWAPI 4.4.0 Injector [RELEASE]` и `W-MODE 1.02` (W-MODE — XeNotRoN);
   включить оба в Plugins.
4. **bwheadless** (матчи без окон) — в репозитории лежит **патченный** билд и
   его исходники: `vendor/bwheadless/bwheadless.exe` (CC0-1.0,
   [tscmoo/bwheadless](https://github.com/tscmoo/bwheadless)). Апстрим v0.1 не
   знает `--slots`/`--minplayers`, которые `arena.exe` передаёт хосту; см.
   `vendor/bwheadless/README.md`. `install.bat` кладёт его в `tools\bwheadless\`;
   путь переопределяется переменной `SC_BWHEADLESS`.

Проверьте, что в `bwapi.ini` раздел `[ai]` содержит полные относительные пути
`bwapi-data/AI/<Bot>.dll`, а в Chaoslauncher включены оба плагина.
Карты берутся из `SC_GAME_DIR\Maps\` вашей установки игры (см. [INSTALL.md](INSTALL.md)).

## Шлюз Battle.net (свой сервер)

Данные шлюза лежат в `servers.json` в корне репозитория: `title`, `gateway` =
**`185.255.132.239:6112`** — PvPGN VPS (с 24.12.2026; TCP+UDP 6112). Аккаунты
хранятся в MariaDB на VPS, регистрация — в клиенте (Battle.net → New Account).
Отдельного LAN-шлюза больше нет: `gateway_lan` равен `gateway` для совместимости.
В реестр пишется только хост (порт Battle.net всегда 6112).

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\set-bnet-gateway.ps1
```

Скрипт берёт `servers.json` с raw GitHub (`main`, при неудаче — локальную копию),
проверяет данные и пишет
`HKCU\Software\Battle.net\Configuration\Battle.net Gateways` (REG_MULTI_SZ).
Параметры: `-Source файл`, `-Url url`, `-Gateway host:port -Title имя`, `-DryRun`,
`-Show`. То же — пункт 8 меню `start.bat`. `arena bnet --host host:port` тоже ставит
шлюз (и открывает игру на входе в Battle.net).

## TUI и характеры ботов

`arena-tui.bat` (или `powershell -ExecutionPolicy Bypass -File tools\arena_tui.ps1`,
пункт 9 меню `start.bat`) — текстовое меню: статус, установка, обновление из GitHub,
шлюз Battle.net, вход в Battle.net, характеры ботов, запуск игры. Работает на
Windows PowerShell 5.1, Python не нужен. Старая Python-версия `tools\arena_tui.py`
осталась для CLI.

Характеры лежат в `bot_characters.json`: у каждого из пяти ботов (ZergBot,
ZergBotEasy, ProtossBot, ArenaBot, RushBot) 4 готовых характера — Сбалансированный /
Агрессор / Экономист / Оборонщик — плюс диапазоны для ручной правки. TUI пишет
выбранные значения в `bwapi-data\results\bot_params_<бот>.txt`; есть «характер для
всех ботов».

**Для тех, у кого есть ИИ:** общий интерфейс — те же `bot_params_*.txt`:
их пишет `tools/train_bot.py` (локальная LLM), свой скрипт или свой бот.
Значения, не совпадающие с пресетами, TUI показывает как «свои значения» и
спрашивает перед перезаписью пресетом. Текущие значения можно сохранить как
локальный «мой характер» (`bot_characters_custom.json`, не в git). В меню есть
шпаргалка «ИИ и свой бот» (тренер, LLM-мост, свой DLL, TCP-протокол). CLI:

```powershell
powershell -ExecutionPolicy Bypass -File tools\arena_tui.ps1 -Status
# необязательно, Python-версия (CLI):
python tools\arena_tui.py --status
python tools\arena_tui.py --list-characters
python tools\arena_tui.py --apply zerg aggressive
python tools\arena_tui.py --apply-all balanced
```

## Документация

- [AGENTS.md](AGENTS.md) — инструкции для ИИ-ассистентов (архитектура, ловушки, правила)
- [docs/INSTALL-SIMPLE.md](docs/INSTALL-SIMPLE.md) — установка простыми словами (для новичков)
- [docs/EVENT.md](docs/EVENT.md) — формат сетевых боёв: локальная подготовка, наш Battle.net, ручной поиск соперника, таблица, финал
- [docs/ONLINE.md](docs/ONLINE.md) — онлайн без PvPGN: сайт-диспетчер + сетевой мост (и запасной P2P LAN/DirectIP)
- [docs/REFERENCES.md](docs/REFERENCES.md) — ссылки про браузерный StarCraft/OpenBW и заметки для продвижения
- [docs/GITHUB-RISK.md](docs/GITHUB-RISK.md) — риск GitHub/DMCA из-за ссылок на сборки StarCraft (разбор)
- [docs/NETWORK-TEST.md](docs/NETWORK-TEST.md) — как провести сетевой тест (RU)
- [docs/PROTOCOL-BRIDGE.md](docs/PROTOCOL-BRIDGE.md) — протокол TCP-моста (состояние + команды)
- [docs/DIAGRAMS.md](docs/DIAGRAMS.md) — схемы: режимы, мост, DLL
- [docs/LOCAL-MODEL.md](docs/LOCAL-MODEL.md) — запуск локальной модели (Strata + Qwen4-35B-A3B) для тренера
- [docs/LOCAL-MODEL-PLAY.md](docs/LOCAL-MODEL-PLAY.md) — полная инструкция-промпт для локальной модели: как играть через мост
- [tools/show/README.md](tools/show/README.md) — автономный шоу-цикл Battle.net: кнопки Win32, джойнер, тренировка через Strata
- [docs/SHOW.md](docs/SHOW.md) — согласованная схема шоу: 2×2-лобби с ботами 1×1, открытые слоты, лимит 5 минут, таймаут по ресурсам, статистика
- [INSTALL.md](INSTALL.md) — требования и сборка

## Лицензия

MIT — см. [LICENSE](LICENSE).

StarCraft: Brood War — торговая марка и собственность Blizzard Entertainment;
файлы игры, карты и BWAPI/Chaoslauncher в репозиторий не входят и не
распространяются. См. [CREDITS.md](CREDITS.md).
