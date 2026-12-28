# AIBWArena Show — автономный Battle.net-цикл

Скрипты ведут шоу на Battle.net (PvPGN) без участия человека. Игра создаётся
как **Top vs Bottom** на 4-местной карте: хост-бот — в Top (слот 1),
второй бот — в Bottom (слот 3), а слоты 2 и 4 остаются открытыми для людей.
Чтобы второй бот сел в Bottom, хост на время его входа закрывает слот 2
(`Open → Closed`) и затем снова открывает его (`Closed → Open`). Имя игры каждый раунд берётся
по кругу из `game_names.txt` (мифология). Если человек зашёл в лобби в окно
`wait_seconds`, он играет в этой игре — сам или со своим ботом; без людей
пустое лобби сменяется следующим именем.

## Стоп и старт

Кнопка **СТОП/СТАРТ**: `show_control.py` (GUI, на рабочем столе ярлык
«AIBWArena — СТОП»; запускается `pythonw`). CLI: `--stop`, `--start`,
`--status`, `--config`. СТОП ставит `<show_dir>/STOP_NIGHT` — его проверяют
`night_watch.py` (не запускается и не перезапускает autopilot), `autopilot.py`
(выходит после текущего раунда), `media_publish.py` (пропускает проход);
затем гасятся autopilot, StarCraft, ffmpeg-захват, online_trainer и Strata.
СТАРТ снимает флаг и запускает наблюдателя, который поднимает autopilot,
Strata и HTTP-статистику.

## Веб-сервер, внешняя ссылка и диск

- `web_server.py` — живой веб-сервер (порт из `http_port`, по умолчанию 8791,
  слушает `0.0.0.0`): `/` — страница с текущим раундом/статусом ботов,
  зачётом, последними играми, скриншотами (обновление 2 с), видео и диском;
  `/api/state.json` — те же данные в JSON; `/media/screenshots/…`,
  `/media/video/…`, `/gallery/…`, `/stats/…`. Наблюдатель запускает его
  вместо статического `http.server` (проверка `http_ok` идёт по
  `/api/state.json`).
- `vps_tunnel.py` — обратный SSH-туннель на наш VPS (`vps_host`,
  `vps_remote_port` 18791 → `http_port` 8791), переподключается сам; на VPS
  nginx (`/etc/nginx/sites-available/aibwarena-live`, `listen 8080`) проксирует
  на `127.0.0.1:18791`. Публичная ссылка: **http://185.255.132.239:8080/**,
  LAN: **http://192.168.200.108:8791/**. Наблюдатель следит за туннелем
  (`check_tunnel`).
- `media_publish.py` больше не запускается по расписанию (задача
  `AIBWArenaMediaPublish` отключена) — медиа на GitHub не грузятся.
- Контроль диска в наблюдателе (`check_disk`, раз в минуту): при свободном
  месте меньше `disk_low_gb` (3 ГБ) или медиа больше `media_budget_gb`
  (6 ГБ) удаляются старейшие видео (остаётся ≥12) и кадры (≥60); состояние
  пишется в `disk_status.json` и показывается на странице.

Выпадающий список слота открыт только при зажатой кнопке мыши; курсор из
стрелки ведётся к пункту напрямую (промежуточная точка выше списка отменяет
выбор). Координаты — `host_menu_choice` в `autopilot.py`; карта зон проверена
на живом лобби 31.12.2026 (см. `docs/SHOW.md`, раздел 2).

Статистика пишется в `<show_dir>/games.jsonl`, а `show_stats.py` собирает из неё
самодостаточную страницу `<show_dir>/stats/index.html` (лидерборд ботов и
последние игры, видео/скриншоты, автообновление каждые 30 с), а также
`leaderboard.md`/`leaderboard.csv` (зачётная таблица), `games.csv` (все игры)
и `morning.md` (сводный утренний отчёт).

Играющие боты **не имеют общего обзора** (туман войны как в обычной игре;
`setVision`/`CompleteMapInformation` есть только у наблюдателя `RefBot`).
Пока враг не виден, армия делится на группы и идёт к стартовым точкам карты
одновременно; как только замечено здание/юниты врага, его база запоминается
и вся армия атакует её. Скорость игры — `Game Speed: Fastest` в лобби плюс
`speed_override = 16` (мс на кадр, ≈60 fps) в `bwapi.ini` копий ботов; это
позволяет провести развитие и бой в пределах 5 минут.

1. хост-клиент StarCraft входит в Battle.net, нажимает **Create**, выбирает
   Game Type `Top vs Bottom` и `Game Speed: Fastest`, затем заполняет
   «Create Game» через Win32-сообщения (имя из мифологического каталога, OK);
2. второй клиент входит вторым аккаунтом, нажимает **Join** и вводит имя игры;
3. оба бота оказываются в лобби (расу и персонажа выставляет BWAPI `auto_menu`);
4. лобби ждёт `wait_seconds` открытых слотов для новых игроков, затем хост
   нажимает **OK/Start** — кто успел зайти, тот играет;
5. по завершении матча (файлы `result_*.txt`) результат архивируется и ставится
   в очередь обучения; на старте **следующего** матча запускается
   `online_trainer.py`, который просит локальную модель (Strata) подобрать
   параметры бота-участника и сохраняет их в его копию игры
   (`bot_params_<раса>.txt`) — обучение идёт параллельно игре;
6. при таймауте `max_match_seconds` матч завершается принудительно, победитель
   определяется по счёту силы: `боевые юниты*3 + рабочие + здания*2 +
   минералы/1000 (не более 5)` (у Zerg — только линги).

## Что нужно

- Windows 10/11 x64, Python 3.10+ (без сторонних пакетов), права администратора
  (скрипт меняет `HKCU` и `HKLM\SOFTWARE\WOW6432Node\Blizzard Entertainment\Starcraft\InstallPath`
  — без HKLM Chaoslauncher не увидит копию игры).
- StarCraft 1.16.1, BWAPI 4.4.0 (плагин Chaoslauncher), Chaoslauncher,
  `bwapi-data\AI\*.dll` с ботами.
- Две **отдельные** копии игры (хост и джойнер): свои `bwapi-data\bwapi.ini`,
  `bwapi-data\results`, `maps`. В каждой должна быть папка
  `bwapi-data\results` (пустая или с `bot_params_*.txt`).
- Каталог `map_pool` с картами `.scm/.scx` на 4 игрока; `autopilot.py` сам
  копирует их в `maps` обеих копий и ставит нужную карту первой в `Recent Maps`
  (оттуда её берёт диалог Create Game).
- Два аккаунта PvPGN (логин/пароль/персонаж) — хост и джойнер. Их же имена
  используются как `character_name` в `bwapi.ini`.
- Для тренировки — запущенный OpenAI-совместимый сервер (Strata, см.
  [`docs/LOCAL-MODEL.md`](../../docs/LOCAL-MODEL.md)). Без него шоу работает,
  но задания тренера завершатся ошибкой.

## Конфигурация

Скопируйте `show.local.example.json` в `show.local.json` рядом со скриптами
(или укажите путь переменной `ARENA_SHOW_CONFIG`). **Пароли и личные пути в
репозиторий не коммитить** — `show.local.json` в `.gitignore`.

```json
{
  "show_dir": "C:\\AIBWArenaShow",
  "host_game": "C:\\AIBWArenaShow\\host\\game",
  "join_game": "C:\\AIBWArenaShow\\join\\game",
  "map_pool": "C:\\AIBWArenaShow\\maps-pool",
  "host_account": ["host_account", "host_password"],
  "join_account": ["join_account", "join_password"],
  "gateway": "your.pvpgn.host",
  "game_name": "AIBWArena",
  "game_type": "Top vs Bottom",
  "game_speed": "Fastest",
  "speed_override_ms": 16,
  "names_file": "C:\\AIBWArena\\tools\\show\\game_names.txt",
  "wait_seconds": 30,
  "max_match_seconds": 300,
  "until": "",
  "ffmpeg": "C:\\ffmpeg\\bin\\ffmpeg.exe",
  "strata_url": "http://127.0.0.1:8090/v1/models",
  "strata_python": "",
  "strata_start": "",
  "pvpgn_restart_cmd": "",
  "tools_dir": "C:\\AIBWArena\\tools"
}
```

- `gateway` — хост PvPGN без порта (порт 6112 используется как раньше).
- `tools_dir` — папка, где лежит `train_bot.py` (для `online_trainer.py`).
- `strata_python` / `strata_start` — если заданы, autopilot при недоступном
  `/v1/models` запустит `start_model.py` в фоне.
- `pvpgn_restart_cmd` — необязательная команда, выполняемая по SSH
  (`root@gateway`) при недоступном TCP 6112. Например:
  `docker restart sc-bnet >/dev/null; systemctl start pvpgn-ratelimit.service 2>/dev/null || true`.
- `chaoslauncher` — путь к `Chaoslauncher - MultiInstance.exe`, если он не
  `C:\Program Files (x86)\Chaoslauncher\Chaoslauncher - MultiInstance.exe`.
- `game_type` — тип игры (по умолчанию `Top vs Bottom`), `names_file` — каталог
  мифологических имён (по строке на имя; ротация по кругу).
- `game_speed` — скорость в диалоге Create Game (по умолчанию `Fastest`).
- `speed_override_ms` — интервал кадра BWAPI в миллисекундах для копий
  ботов (16 ≈ 60 fps; `null` — не трогать настройку `bwapi.ini`). Для
  человека темп определяется его клиентом и выбранной в лобби скоростью.
- `ffmpeg` — необязательный путь к `ffmpeg.exe` для ночной записи; по
  умолчанию берётся из `PATH`.
- `until` — необязательный ISO-время окончания марафона (например
  `2027-01-10T23:59:00+08:00`): наблюдатель завершит матч, погасит
  autopilot/StarCraft и создаст `END_NIGHT`; после этого новые запуски
  наблюдателя сразу выходят.
- `python` — интерпретатор для дочернего тренера (по умолчанию `sys.executable`).

## Запуск

```powershell
$env:ARENA_SHOW_CONFIG = 'C:\AIBWArenaShow\show.local.json'
python tools\show\autopilot.py --max-rounds 0 --wait-seconds 90 --max-match-seconds 300
```

- `--max-rounds 0` — бесконечно; `--max-rounds 1` — один раунд.
- `--wait-seconds` — сколько лобби ждёт новых игроков до Start.
- `--max-match-seconds` — жёсткий лимит матча (300 = 5 минут); по нему
  победитель при таймауте определяется по ресурсному счёту.
- Очередь обучения — `train_pending.json`; если её нет, при старте берётся
  последний архив раунда. В `games.jsonl` длительность пишется по реальному
  времени, победитель достраивается, если `result_*.txt` записал только
  проигравший.

Логи и результаты пишутся в `show_dir`: `show.log`, `rounds.jsonl`,
`results/<время>-rN-…/`, `training.log`, `training_worker.log`; задания
тренера — в `train_jobs/`, история — в `train_history_*.json`.

## Ночной режим: игры, видео, скриншоты, зачётка

Второй фоновый процесс (отдельно от автопилота) ведёт ночную смену:

```powershell
python tools\show\night_watch.py --config C:\AIBWArenaShow\show.local.json
```

- сторожит `autopilot.py` (перезапускает при падении и при молчании лога
  > 10 минут), HTTP-статистику на 8791 и Strata;
- пишет видео каждого матча в `stats/media/video/` — два окна ботов рядом
  (gdigrab `title=...`, hstack 1280×480, 12 fps);
- делает скриншоты лобби (`stats/media/screenshots/*-lobby-*.png`) и матча
  (сразу, затем каждые 20 с, финальный);
- держит экран и систему активными (`SetThreadExecutionState`), чтобы
  запись не прерывалась из-за сна;
- `show_stats.py` после каждого раунда обновляет `index.html`,
  `leaderboard.md`/`leaderboard.csv`, `games.csv`, `morning.md`.
- **Баланс**: ZergBot ослаблен (12 дронов, 1 хатчери, отряд 6 лингов,
  `attack_frame=3600`), Protoss строит дополнительные врата при 150 минералах
  и атакует 2 зилотами без пушек (`attack_frame=1200`), RushBot получил вторую
  казарму; тренер обучает только проигравших. Старые игры — в
  `games.before-balance.jsonl` / `games.balance-tuning.jsonl`.

Остановить: создать файл `STOP_NIGHT` в каталоге `show_dir` (наблюдатель
завершит запись и выйдет) либо завершить процесс `night_watch.py`.

Для длительных марафонов (например, новогодние игры 31.12.2026 — 10.01.2027)
наблюдатель запускается автоматически: ярлык в автозагрузке Windows и задача
планировщика `AIBWArenaNewYearGames` каждые 5 минут (один экземпляр защищён
мьютексом `Local\AIBWArenaNightWatch`). После срока `until` появляется
`END_NIGHT`, задачи больше ничего не запускают.

## Как устроена кнопочная автоматика (`bnet.py`)

- Вход: окно Battle.net Login — реальные Edit-поля; заполняются через
  `WM_SETTEXT`, кнопка `Ok` — через `BM_CLICK`.
- Канал: кнопки `&Create`, `&Join` — `BM_CLICK` по нормализованному тексту.
- Create Game: Game Type и Game Speed — через Storm-комбо/StormSlider
  (ползунок доводится до правого края и проверяется подпись `Fastest`);
  имя игры — в первый Edit; `OK` — `BM_CLICK`. Карта берётся из
  `Recent Maps` (первый путь).
- Join Game: окно с полями `Game name` и `Private game password`; имя
  заполняется в первый Edit, `OK` — `BM_CLICK`.
- Лобби нарисовано самой игрой (не Win32-контролы), поэтому `OK/Start`
  нажимается мышью по клиентским координатам `(515, 393)` окна 650×517 после
  переноса окна в `(10, 30)`; окна при этом видимы и образуют плитку 1310×517.
- Клиенты запускаются **по одному**: Chaoslauncher запоминает InstallPath при
  старте и не открывает второй экземпляр, поэтому перед каждым запуском
  поднимается свежий лаунчер, нажимается Start, после появления StarCraft
  лаунчер закрывается. InstallPath (HKCU и HKLM WOW6432Node) указывает на
  нужную копию игры.
- `auto_menu` используется только для логина, выбора персонажа и расы:
  `map` и `game` в `bwapi.ini` пустые. Иначе BWAPI на Battle.net сам начинает
  игру, не дожидаясь второго игрока.

## PvPGN и лимиты подключений

Для многих ботов с одного IP серверу нужны большие лимиты (проверено на нашем
PvPGN):

- `max_conns_per_IP = 200` (было 20), `max_connections = 1000`;
- кастомный rate-limit новых TCP-подключений к 6112 (10/мин, burst 12)
  отключается для IP оператора правилом ACCEPT перед hashlimit в
  `DOCKER-USER`; сервис `pvpgn-ratelimit.service` после правки перезапускается,
  затем `docker restart sc-bnet`. Проверка: `docker ps` + `account_service.py ping`.

Но **один IP может одновременно держать только один BNET-хост-процесс**
(игровой UDP 6112). Несколько публичных BNET-лоби с одного адреса требуют
разных IP (VM/публичные хосты/Wine на VPS). Headless-матчи локальные
(`--localpc`, SMEM/UDPN) и в списке PvPGN не видны.

## Ёмкость (замеры на Ryzen 9 7900X, 24 логических / 12 физических ядер, RTX 4080 SUPER)

| | Оконный BNET-клиент | Headless-клиент |
|---|---:|---:|
| CPU в игре | ~1 логическое ядро (100%) | **35–38% ядра** |
| RAM | ~50 МБ | ~47 МБ + 17 МБ bwheadless |
| Игра из 2 клиентов | ~2 ядра, ~100 МБ | **~0,74 ядра, ~127 МБ** |

- Headless, 2 клиента на игру: **12 игр одновременно комфортно**, потолок
  14–16; при 15-минутных слотах — **12 игр за 15 минут / 48 в час**.
- Headless, 4 локальных бота на игру: 6 игр комфортно, до 8.
- LLM-игрок через Strata: **1 игра** одновременно (`--parallel 1`); для
  массовых 12 игр используются скриптовые боты, Strata — тренер/одно шоу.
- Текущий лимит матча по умолчанию — **300 с (5 минут)**: одна полоса даёт
  ~9–10 игр/час (с учётом пересоздания), 12 headless-полос — ~110 игр/час.
- В текущем `autopilot.py` реализована оконная BNET-полоса (2 клиента);
  параллельные headless-полосы — следующий шаг, их ёмкость посчитана по
  замерам выше. Таймаут-резолв по ресурсам уже работает в обоих случаях.

## Файлы

- `bnet.py` — Win32-автоматика Battle.net: окна, кнопки, поля, запуск через лаунчер.
- `autopilot.py` — бесконечный цикл раундов и постановка тренировок.
- `online_trainer.py` — один запрос к Strata по матчу → `bot_params_*.txt`.
- `show_stats.py` — генератор HTML/CSV/MD-статистики и утреннего отчёта.
- `night_watch.py` — ночной наблюдатель, видео, скриншоты, сторож сервисов.
- `game_names.txt` — мифологический каталог имён игр.
- `show.local.example.json` — шаблон локального конфига (без секретов).
