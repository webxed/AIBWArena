# AGENTS.md — инструкции для ИИ-ассистентов

Проект **AIBWArena** (AI Brood War Arena): открытая арена для ИИ-агентов в
StarCraft: Brood War 1.16.1 + BWAPI 4.4.0. Люди и боты играют матчи, FFA,
рубилова; внешний ИИ подключается по TCP; локальная LLM может играть и
тренировать параметры ботов; трансляция — плитка из окон игры через ffmpeg.

Язык документации и комментариев — русский. Лицензия — MIT. Онлайн без PvPGN — `docs/ONLINE.md`.

Формат события — `docs/EVENT.md` (принят 19.12): участник локально готовит бота,
в назначенное время заходит в наш Battle.net (PvPGN) и вручную ищет соперника;
бой → статистика → турнирная таблица; дата финала назначается отдельно.

## Структура

```
arena/          Rust-движок (workspace): arena, arena-win, ai-client
  crates/arena        главный CLI: матчи, FFA, шоу, повтор, захват, мост, арбитр
  crates/arena-win    Windows-хелпер: окна игры, клики, tile, title, launcher-start
  crates/ai-client    эталонный клиент TCP-моста
bots/           C++ DLL-боты (BWAPI AIModule) + .vcxproj (Win32, v143)
  Source/*.cpp|*.h    ArenaBot (ExampleAIModule), RushBot, ZergBot, ZergBotEasy,
                      ProtossBot, RefBot, IdleBot, BridgeBot, Dll.cpp (экспорт)
tools/          Python/PowerShell: bridge_client, llm_client, train_bot,
                ffa_*, drop_watch, pack.ps1, draw_diagrams
launcher/       .bat-меню для пользователя
docs/           PROTOCOL-BRIDGE, DIAGRAMS(+png)
```

## Сборка и проверка

```powershell
cd arena; cargo build --release      # target/release/{arena,arena-win,ai-client}.exe
msbuild bots\ZergBot.vcxproj /p:Configuration=Release /p:Platform=Win32 /p:PlatformToolset=v143
```
- Ботам нужны `include/` и `BWAPILIB/` из BWAPI 4.4.0 в корне репо (`../include`,
  `../BWAPILIB/BWAPILIB.vcxproj`); в репо их нет — они в .gitignore. У BWAPILIB.vcxproj
  toolset `v141_xp`, поэтому в msbuild передаётся `/p:PlatformToolset=v143`.
- `ExampleAIModule.dll` разворачивается в игру как **ArenaBot.dll**.
- После изменений: `cargo build --release`, `py_compile` для .py,
  `Parser::ParseFile` для .ps1; в git не коммитить `target/`, exe, dll, zip, логи.

## Переменные окружения

`SC_GAME_DIR` (по умолчанию `C:\Program Files (x86)\Starcraft`),
`SC_BWHEADLESS` (`tools\bwheadless\bwheadless.exe`), `SC_LAUNCHER` (Chaoslauncher),
`SC_RUN_DIR` (`matches`), `SC_KEEP` (не гасить игру после матча),
`ARENA_LLM_BASE` (`http://127.0.0.1:8090/v1`), `ARENA_MODEL`, `ARENA_EXE`,
`SC_RESULTS_DIR`.

## Архитектура движка (arena)

Команды: `status, match, test, referee, play, ai, bnet, demo, ffa, replay, cast, show, stop, host, help`.
- `match` — headless 1v1: хост + гость через `bwheadless`, AI-список в `bwapi.ini`.
- `ffa` — 4 бота (`--players N`, `--windows 0..N`, `--ref` — добавить RefBot).
  Оконный запуск: на каждое окно пишется `character_name` (профили `arena, a2, a3, a4, a5`),
  `auto_menu = LAN`, `game = JOIN_FIRST`, `wait_for_min_players`. Запуск идёт
  **перекрыто**: ждём появления процесса StarCraft (не окна), 1.8 с на чтение ini.
- `show` — 4 бота headless + арбитр в одном окне (хост — окно с `RefBot.dll`).
- `demo` — два бота в двух окнах; `replay` — повтор в окне; `cast` — ffmpeg.
- `ai` — мост: `BridgeBot.dll` слушает/подключается к `127.0.0.1:7777` (клиент слушает).
  Формат: `hello arena-bridge`, `S {json}` (кадр, минералы, газ, supply, units, enemies,
  enemy_start), команды: `train/build/attack x y/move x y/quit`, `bye win|lose`.

### Ключевые ловушки движка

- `bwapi.ini`: AI задаётся **полным относительным путём** `bwapi-data/AI/X.dll`.
- Окна игры подписываются ботами: `SetWindowTextA` на своём `SWarClass`-окне +
  `drawTextScreen` (имя и раса). Заголовки уникальны (`ZergBot (Zerg)` и т.п.) —
  по ним ffmpeg захватывает кадры.
- `arena-win launcher-start` нажимает кнопку `Start` в Chaoslauncher через
  **BM_CLICK** дочерней кнопке (клик по координатам промахивается без фокуса).
- `arena-win tile`: для >4 окон — 3 колонки с нахлёстом (0/635/1270);
  `MoveWindow(..., repaint=0)`, иначе виснет.
- Окна: `arena-win title --prefix`, `find-windows --min-width 400`.

## Боты (C++)

- Параметры читаются из `bwapi-data/results/bot_params_<раса>.txt`
  (`probe_cap, zealot_squad, cannons, gateways, supply_low, drone_cap, ling_squad,
  hatchery_max, ling_cap, worker_cap, attack_squad, attack_frame`).
- **Фаза развития**: до `attack_frame` (по умолчанию 1800; в 5-минутном
  шоу-формате при `speed_override=16` это ранний рубеж, реальная атака — как
  только собран отряд) бот не идёт в атаку, только обороняется; после —
  обычная атака. Стартовые отряды для шоу (баланс 31.12.2026): Zerg 6 лингов
  (12 дронов, 1 хатчери, attack_frame 3600), Protoss 2 зилота (врата при 150
  минералах раньше зилотов, пушки/форж только при cannons>0, attack_frame
  1200), Arena 4 морпеха (attack_frame 1500), Rush 5 морпехов (вторая казарма).
  Тренер Strata обучает только проигравших.
- **Обзор**: у играющих ботов общего обзора нет — туман войны как в обычной
  игре; на кадре 30 им только выставляется `setAlliance` с арбитром (не бить
  его). `setVision`/`CompleteMapInformation`/`setRevealAll` есть только у
  наблюдателя `RefBot`; играющим ботам их не давать.
- **Камера-режиссёр** у каждого бота: каждые 8 кадров ищет точку, где больше всего
  врагов в радиусе 400; гистерезис (переключение только если на 3+ врага больше),
  плавный ход (25% расстояния), иначе — центр своей армии/своя база.
- Поиск цели: перебор `Broodwar->enemies()` (ближайший видимый враг). Пока
  враг не виден, `Player::getStartLocation()` у противника невалиден (туман),
  поэтому армия делится на группы и идёт к стартовым точкам
  `Broodwar->getStartLocations()` (свою исключая); замеченное здание врага
  запоминается в `g_enemy_start` и атакуется всей армией. `Broodwar->enemy()`
  в FFA смотрит только на одного — не использовать.
- `RefBot`: `CompleteMapInformation`, `setRevealAll`, `direct_camera` (включается
  раскомментированием вызова в onFrame), пишет `ref_state.txt`/`ref_result.txt`; имя
  арбитра для обзора пишет в `referee.txt`.
- `drop_watch.ps1`: при выбывании бота у остальных встаёт диалог `Waiting for players`
  — скрипт ловит его по пикселям кнопки `Drop Players` (окно 650×520) и кликает.

## Трансляция

- Плитка: ffmpeg `gdigrab -i "title=<BotName> (Race)"` ×N →
  `xstack=inputs=N:layout=...` → libx264 → `mpegts udp://127.0.0.1:1234` → `ffplay`.
- Заголовки окон = имена ботов; имена — часть кадра (остаются в записи).
- `arena cast --mosaic --tiles N --out file|--rtmp URL` тоже умеет плитку.

## Инструменты

- `tools/bridge_client.py` — эталонный клиент моста.
- `tools/llm_client.py` — LLM-клиент моста (OpenAI-совместимый сервер): на каждый
  `S`-кадр (не чаще cooldown) спрашивает модель, отвечает одной командой.
- `tools/train_bot.py` — тренер параметров по матчам (`--race protoss|zerg|arena|rush`).
- `tools/ffa_collect.ps1`, `ffa_series.ps1`, `ffa_stats.ps1` — сбор статистики рубилов.
- `tools/quickstart.ps1` + `launcher/AIBWArena.bat` — консольные сценарии:
  1) ИИ — учить бота (LLM-тренер train_bot.py, свой ИИ через мост arena ai, характеры
  через arena_tui.ps1 -CharactersOnly); 2) Сетевая игра — выбор расы Terran/Zerg/Protoss/
  Random (пишется race= в [auto_menu] bwapi.ini) → публичный/LAN шлюз → arena bnet --host;
  3) Просто поиграть локально (против бота / демо); 4) диагностика/установка.
- `tools/arena_tui.ps1` — TUI на PowerShell 5.1 (основной, Python НЕ нужен):
  статус, установка, обновление, шлюз/вход Battle.net (выбор public/LAN), характеры,
  шпаргалка ИИ, запуск игры; `-Status` — вывести и выйти. `arena-tui.bat` (корень) и
  пункт 9 `start.bat` вызывают его. `tools/arena_tui.py` — старая Python-версия (CLI).
  ВАЖНО: .bat-файлы хранятся с CRLF (`.gitattributes: *.bat -text`) — cmd ломает LF.
- `bot_characters_custom.json` (локальный, .gitignore) — личные «мои характеры» из TUI;
  TUI показывает несовпадающие с пресетами значения как «свои» и переспрашивает перед
  перезаписью (это путь ИИ-тренировки/своего бота). Пункт меню «ИИ и свой бот — шпаргалка».
- `bot_characters.json` — характеры ботов: 5 ботов × 4 пресета (balanced, aggressive,
  economic, turtle) + min/max/step; TUI пишет `bwapi-data\results\bot_params_<бот>.txt`.
  `clean_results()` в движке сохраняет файлы `bot_params_*` (иначе матч их стирал!).
- `tools/set-bnet-gateway.ps1` — автонастройка шлюза Battle.net в реестре
  (`HKCU\Software\Battle.net\Configuration` / `Battle.net Gateways`, REG_MULTI_SZ):
  `servers.json` в корне репо (`title`, `gateway` = host[:port]) — данные с raw GitHub
  (ветка main), фолбэк на локальный файл; `-Source`, `-Url`, `-Gateway`/`-Title`,
  `-DryRun`, `-Show`. Вызывается из меню `start.bat` (пункт 8). Сейчас `gateway` пуст.
- `tools/pack.ps1` — тонкий архив (без игры!): exe, лаунчеры, tools, docs, DLL ботов
  из `bots\Release` (в архиве папка `bots\`) и патченный `bwheadless` из `vendor\bwheadless`.
- `tools/show/` — шоу-цикл на PvPGN: `autopilot.py` (Top vs Bottom 2×2, боты
  в разных командах, `Game Speed: Fastest` + `speed_override=16` мс ≈ 60 fps,
  очередь обучения Strata на старте следующего матча, реальная длительность и
  победитель в статистике), `bnet.py` (Win32-кнопки/слайдеры), `online_trainer.py`,
  `show_stats.py` (HTML + `leaderboard.md/csv`, `games.csv`, `morning.md`),
  `night_watch.py` (ночной сторож autopilot/HTTP/Strata, запись видео и
  скриншотов в `stats/media/`, мьютекс, `until`/`END_NIGHT`, автозапуск
  планировщиком и ярлыком); схема — `docs/SHOW.md`.
- `tools/install.ps1` — установка с нуля (`install.bat` в корне): игра 1.16.1 (в `<Dir>\game`),
  BWAPI 4.4.0 (bwapi-data в игру, Chaoslauncher и include в поставку), bwheadless,
  ffmpeg, релиз AIBWArena; параметры: `-Dir`, `-GameDir`, `-SkipFfmpeg`, `-NoLaunch`.
  Распаковка 7z — через `tar.exe` (Windows 10 1803+) или 7z.exe. Скрипт сохранён
  в UTF-8 с BOM (нужно для Windows PowerShell 5.1).

## Быстрая загрузка для ИИ (ссылки на игру в репо не публикуем)

**StarCraft: Brood War 1.16.1 игрок берёт сам** — ссылки на её сборки вынесены из
репозитория (риск DMCA, см. `docs/GITHUB-RISK.md`) в отдельный md вне git.
В репо их не возвращать.

Остальное можно скачать (проверено 19.12.2026, HTTP 200):

```powershell
$d = "$env:USERPROFILE\Downloads\aibwarena-install"; New-Item -ItemType Directory -Force $d | Out-Null
Invoke-WebRequest 'https://github.com/bwapi/bwapi/releases/download/v4.4.0/BWAPI.7z' -OutFile "$d\BWAPI.7z"
# bwheadless — уже в репо: vendor\bwheadless\bwheadless.exe (патченный, CC0)
Invoke-WebRequest 'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip' -OutFile "$d\ffmpeg.zip"
```

- StarCraft: Brood War 1.16.1 — нужна своя лицензионная копия (ссылок здесь нет).
- BWAPI 4.4.0 (LGPL-3.0): https://github.com/bwapi/bwapi/releases/tag/v4.4.0
  (`BWAPI.7z` внутри: `include/`, `Starcraft/bwapi-data/`, `Chaoslauncher/` с плагинами; ещё есть `BWAPI_Setup.exe`).
- Chaoslauncher: https://github.com/MasterOfChaos/Chaoslauncher (лицензии в репо нет — только ссылка).
- bwheadless (CC0-1.0): в репо `vendor/bwheadless` — патченный (--slots/--minplayers), исходники и README там же; апстрим tscmoo/bwheadless v0.1 без патча не подходит.
- ffmpeg: https://ffmpeg.org/download.html, Windows-сборка выше.
- Пошаговая раскладка — в `tools/install.ps1` или `install.bat` (он делает всё это сам).
## Внешние зависимости — где брать

В репозиторий не входят и агентом не скачиваются автоматически:

| Компонент | Ссылка | Лицензия | Что взять |
| --- | --- | --- | --- |
| StarCraft: Brood War 1.16.1 | своя копия у пользователя | Blizzard | папка игры → `SC_GAME_DIR` |
| BWAPI 4.4.0 | https://github.com/bwapi/bwapi/releases/tag/v4.4.0 | LGPL-3.0 | `BWAPI.7z`/`BWAPI_Setup.exe`; внутри `include/`, `Starcraft/bwapi-data/`, `Chaoslauncher/` с плагинами |
| Chaoslauncher | https://github.com/MasterOfChaos/Chaoslauncher | файла лицензии нет — только ссылка | `Chaoslauncher - MultiInstance.exe` + плагины `BWAPI 4.4.0 Injector [RELEASE]`, `W-MODE 1.02` (XeNotRoN) |
| bwheadless | `vendor/bwheadless` (CC0-1.0, апстрим tscmoo/bwheadless) | `bwheadless.exe` → `tools\bwheadless\` или `SC_BWHEADLESS`; патч `--slots`/`--minplayers` |
| ffmpeg/ffplay | https://ffmpeg.org | LGPL/GPL | внешние exe в PATH |
| LLM-сервер | любой OpenAI-совместимый (`ARENA_LLM_BASE`) | — | не требуется для сборки |

Порядок для агента: `include/` и `BWAPILIB/` из BWAPI — в корень репо (для сборки `bots/*.vcxproj`);
`BWAPI.dll` + `bwapi-data/` — в игру; Chaoslauncher и плагины — установить
пользователю; карты — из `SC_GAME_DIR\Maps\` (не скачивать). В коммиты эти
файлы не добавлять (см. `.gitignore` и правила ниже).


## Известные ограничения (на момент 0.1.0)

- Боты развиты слабо: зерг — линги, терран — морпехи, протосс — зилоты (+драгуны
  после ядра, но до газа/ядра часто не доходит); техи — следующий шаг.
- FFA часто заканчивается по таймауту без победителя.
- Арбитр-игрок без защиты выбывает быстро; общий обзор у него только через игроков.
- Демки/записи/скриншоты в репозиторий не коммитить (см. .gitignore): место —
  GitHub Releases / внешний хостинг.

## Правила для агента

1. Читай этот файл и локальные рабочие заметки (`docs/STATE.md`, `docs/HANDOFF-*.md`, в .gitignore) перед изменениями; не дублируй секреты и
   локальные пути в код/доки (используй переменные окружения).
2. Никогда не добавляй в репозиторий игру, карты, .rep, .env, пароли, IP, бинари,
   `target/`, `build/`.
3. Правки кода — небольшими патчами, с проверкой сборки/синтаксиса; после удачных
   изменений обновляй локальный `docs/STATE.md` (не коммитится).
4. Не запускай `arena stop` во время чужих тестов; фоновые процессы — отдельными
   `Start-Process` (они переживают сессию).
5. Коммиты — на русском, короткие (`init:`, `fix:`, `docs:`).
6. **Пуш на GitHub — только по явной команде пользователя.** Локальные коммиты
   можно; `git push`, `gh repo create`, `gh release create` и любые публикации —
   только после прямого «пушь» / «публикуй» от пользователя. Не пушить и не
   создавать репозиторий или релиз по своей инициативе.
