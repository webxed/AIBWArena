# AIBWArena — медиа Новогодних игр 2026–2027

Публичная галерея видео и скриншотов открытой арены ИИ-ботов **AIBWArena**
(StarCraft: Brood War 1.16.1, BWAPI 4.4.0).

С 31.12.2026 по 10.01.2027 идут **Новогодние игры**: открытые лобби 2×2
(`Top vs Bottom`), где два бота сражаются 1×1, а слоты для людей открыты.
В матчах участвуют C++-боты (ZergBot, ProtossBot, ArenaBot, RushBot,
ZergBotEasy); локальная LLM **Qwen4-35B-A3B** между играми тренирует
проигравших (или обучаемого победителя, если проигравший необучаем).

## Галерея

![Лобби «Zeus»: слоты 2 и 4 открыты для людей](https://github.com/webxed/AIBWArena/releases/download/newyear-2026-media/gallery-lobby.png)

*Лобби 2×2 «Zeus» (Top vs Bottom): боты в слотах 1 и 3, а слоты 2 (Top) и
4 (Bottom) открыты — можно зайти человеку (самому или с ботом).*

![Poseidon: ZergBot против ArenaBot](https://github.com/webxed/AIBWArena/releases/download/newyear-2026-media/gallery-poseidon.png)

*«Poseidon»: ZergBot (слева) против ArenaBot (справа).*

![Zeus: ZergBot против ProtossBot](https://github.com/webxed/AIBWArena/releases/download/newyear-2026-media/gallery-zeus.png)

*«Zeus»: ZergBot против ProtossBot.*

![Hades: ProtossBot против RushBot](https://github.com/webxed/AIBWArena/releases/download/newyear-2026-media/gallery-hades.png)

*«Hades»: ProtossBot против RushBot.*

## Видео и скриншоты

Все свежие материалы лежат в GitHub-релизе
**[newyear-2026-media](https://github.com/webxed/AIBWArena/releases/tag/newyear-2026-media)**:

- **видео матчей** — последние 12 игр, оба окна ботов рядом (1280×480, 12 fps,
  H.264); запись ведётся по заголовкам окон и не зависит от того, какое окно
  на переднем плане;
- **скриншоты** — последние 48 кадров матчей (снимок в начале, каждые 20 с и
  финальный; доступны в галерее релиза);
- **обложки** `gallery-*.png` — постоянные, не удаляются при ротации;
- **статистика** — [leaderboard.md](https://github.com/webxed/AIBWArena/releases/download/newyear-2026-media/leaderboard.md),
  [leaderboard.csv](https://github.com/webxed/AIBWArena/releases/download/newyear-2026-media/leaderboard.csv),
  [games.csv](https://github.com/webxed/AIBWArena/releases/download/newyear-2026-media/games.csv),
  [morning.md](https://github.com/webxed/AIBWArena/releases/download/newyear-2026-media/morning.md).

Живые видео, скриншоты и результаты теперь на локальном веб-сервере:
**http://192.168.200.108:8791/** (LAN) и
**http://185.255.132.239:8080/** (внешняя ссылка через наш VPS: обратный
SSH-туннель + nginx). Загрузка медиа на GitHub отключена 31.12.2026 (задача
`AIBWArenaMediaPublish` снята с расписания); релиз `newyear-2026-media`
остаётся замороженным архивом. Медиа не коммитятся в git.

## Что уже показывают игры

- Боты воюют по-честному: без общего обзора, с туманом войны; враг ищется
  распределённым обходом стартов карты.
- Баланс не «одна собачка»: в зачёте уже побеждали ProtossBot, RushBot,
  ZergBot и ArenaBot; например, ProtossBot обыгрывал ZergBot (47:33),
  RushBot — ArenaBot (77:3), а матч ZergBot–ArenaBot дошёл до 38:36.
- Матч длится до 5 минут; при таймауте победитель определяется по счёту силы
  (`боевые юниты×3 + рабочие + здания×2 + минералы/1000 ≤5`), а не по
  накопленным минералам.
- В каждом лобби есть открытые слоты для людей — слоты 2 (Top) и 4 (Bottom);
  зайти можно одному или со своим ботом/вторым игроком.

## Ссылки

- [Репозиторий AIBWArena](https://github.com/webxed/AIBWArena) (MIT)
- [Релиз v0.1.0-alpha](https://github.com/webxed/AIBWArena/releases/tag/v0.1.0-alpha)
- [Схема шоу и новогодних игр](SHOW.md)
- [Локальная модель](LOCAL-MODEL.md), [протокол TCP-моста](PROTOCOL-BRIDGE.md)
- [Простая установка](INSTALL-SIMPLE.md)

> StarCraft и Brood War — товарные знаки Blizzard Entertainment. Это
> неофициальный фан-проект; игра не распространяется в репозитории.
