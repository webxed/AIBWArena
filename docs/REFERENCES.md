# Ссылки и заметки: браузерный StarCraft, OpenBW, ретро-сообщество

Собрано 20.12.2026. Все 7 ссылок из сообщения пользователя открыты (HTTP 200).
Цифры GitHub (звёзды/даты) — из GitHub API на эту дату, могут меняться.
Ссылки — чужие материалы; картинки/тексты оттуда не копировать без указания источника.

## Исходные ссылки

1. https://habr.com/ru/articles/383875/
2. https://github.com/emnh/rts
3. https://github.com/gloomyson/SC_Js
4. https://www.war2.ru/modules/newbb_plus/viewtopic.php?topic_id=2321&forum=2
5. https://github.com/OpenBW/openbw
6. https://ixbt.games/news/2026/07/26/issledovatel-ii-vypustil-brauzernuiu-versiiu-starcraft-na-dvizke-openbw-s-podderzkoi-multipleera.html
7. https://openbw.heiner.ai
8. https://habr.com/ru/articles/416743/

## Что там

### 1. Habr, 8 сен 2015, alizar — «HTML5-версия StarCraft»

https://habr.com/ru/articles/383875/

- Пост про демо-порт StarCraft/Brood War на HTML5 (автор Ryuta, исходники — `gloomyson/StarCraft`,
  затем `gloomyson/SC_Js`). Работает в браузере, но это **демо-уровни, не полная игра**.
- Автор поста сам предупреждает: в репозитории проприетарная графика Blizzard — возможны претензии.
- В конце упомянут `emnh/rts` как «порт StarCraft 2 на WebGL».

### 2. gloomyson/SC_Js

https://github.com/gloomyson/SC_Js

- GitHub API: 596★, 68 форков; создан 2016-07-13, последний push 2017-10-09; **MIT**;
  JavaScript. Описание: «Classic RTS game using html5 canvas and javascript, only js codes,
  all copyrighted materials removed».
- README: классический RTS на canvas; нужно вытащить ресурсы из оригинального StarCraft
  в `bgm`/`img` (или указать CDN `www.nvhae.com/starcraft`); уровни (кампания, HUNTERXHUNTER,
  ProtectAthena, Tower Defense), есть повтор, экспериментальный сетевой режим (уровень 2,
  чат) через Node.js websocket (`GameRule\SC_server.js`), Android APK.
- Это **не оригинальный движок**, а самостоятельная JS-реализация; не путать с OpenBW.

### 3. emnh/rts

https://github.com/emnh/rts

- GitHub API: 168★, 20 форков; создан 2015-07-08, push 2023-09-06; **GPL-2.0**; JavaScript/ClojureScript.
- README: **незавершённый проект** (RTS-прототип, в т.ч. SC2 на WebGL). Демо SC2 не работает —
  хостинг файлов умер; legacy-версия на JS, новая на ClojureScript; нужны MongoDB, логины.
  В TODO — «Networking with peer.js», атака, строительство и т.д.
- Для нас — только исторический контекст «как пытались делать RTS в браузере», не движок.

### 4. war2.ru, форум, тема 2321 (февраль 2018)

https://www.war2.ru/modules/newbb_plus/viewtopic.php?topic_id=2321&forum=2

- Тред сообщества Warcraft II (сайт живой: турниры, сервер, Discord): пост FX со ссылками
  на новости 2015 года про HTML5-порт StarCraft; ответ Zelya.
- Zelya: серьёзная наработка по онлайн-StarCraft — это **OpenBW** (openbw.com), в частности
  просмотрщик реплеев; «ребята аккуратно переносят движок Starcraft-а в opensource»;
  контент по-прежнему под копирайтом, играть можно только с оригинальной игрой; сама
  «новость про HTML5-порт» — сомнительная (спор про то, откуда взяты C/C++ исходники).
- Треду 8 лет — но показывает, что ретро-аудитория 30+ на war2.ru жива и знает OpenBW.

### 5. OpenBW/openbw

https://github.com/OpenBW/openbw

- GitHub API: 281★, 68 форков; создан 2016-12-21, последний push 2026-08-13; C++;
  лицензия в API **не указана** (проверять файлы репо). Описание: «OpenBW — free and
  open-source Best Wargame».
- README: только ссылка на инструкции по сборке — https://github.com/OpenBW/bwapi.
- По новостям/Shazoo: открытая C++-реализация движка StarCraft: Brood War; воспроизводит
  поведение оригинала; **header-only библиотека**; проект старше бума ИИ-ассистентов;
  игровые данные не входят — нужна оригинальная игра. Существует форк BWAPI **4.2.0**
  под бэкенд OpenBW (с обычной Brood War он уже не работает); на OpenBW строится
  StardustDevEnvironment и т.п. Автор — Вегард Мелла (tscmoo), известный ботами и SSCAIT.

### 6. ixbt.games, 26 июля 2026 — браузерный StarCraft на OpenBW с мультиплеером

https://ixbt.games/news/2026/07/26/issledovatel-ii-vypustil-brauzernuiu-versiiu-starcraft-na-dvizke-openbw-s-podderzkoi-multipleera.html

- Heinrich Kuttler (исследователь ML, NetHack Learning Environment) выпустил браузерную
  версию StarCraft на движке OpenBW; по его словам — «с небольшой помощью Fable» (Anthropic).
- «OpenBW сильно недооценена. Это header-only библиотека, попиксельное переосмысление
  первой StarCraft… уже поддерживается игра 1 на 1 через WebRTC!»
- Доступны все три расы, карта «Weave»; звук; пока только десктопные браузеры;
  возможны баги интерфейса.
- Дополнительно (Shazoo, 25.07.2026, https://shazoo.ru/2026/07/25/187772):
  мультиплеер через **WebRTC без выделенного сервера** — один игрок создаёт матч и получает
  код приглашения, второй вставляет и шлёт ответный код, затем соединение напрямую;
  игровые файлы не входят, при первом запуске страница качает ~90 МБ; управление как
  в StarCraft; скорость игры настраивается; есть отдельная кнопка сдачи.

### 7. openbw.heiner.ai — OpenBW Web

https://openbw.heiner.ai

- Веб-приложение «OpenBW Web» (WebAssembly). Настройки: скорость игры (Slowest…Fastest),
  показ линий приказов/точек сбора, полноэкранный режим, Alt/Esc, сдача партии.
- Управление: выбор кликом/рамкой, двойной клик — все того же типа, Shift, команды
  по горячим клавишам, Ctrl+цифры — группы, камера — краем/стрелками/колесом/миникартой;
  есть touch-управление (ландшафт).
- Кнопки: **Save replay (.rep)**, Look at map, New game; при первом запуске
  «downloads ~90 MB of game data».

### 8. Habr, 21 июля 2018, humbug — «Бот для Starcraft на Rust, C и на любом другом языке»

https://habr.com/ru/articles/416743/

- 13 мин чтения; хабы C++, Rust, «Ненормальное программирование», «Разработка игр»; охват 33K.
- Начало: Halt предложил автору выучить Rust; начали с «hello world» — динамической
  библиотеки под Windows, которая грузится в адресное пространство StarCraft и управляет юнитами.
- Содержание: BWAPI и сообщество ботов; FFI в Rust (пример snappy), rust-bindgen;
  обёртка BWAPI-C (RnDome/bwapi-c); типы ботов — «модуль» (DLL: newAIModule/gameInit, события)
  и «клиент»; bwapi-sys и bwapi-rs; пример бота на Rust (сборка i686-pc-windows-gnu,
  DLL в bwapi-data, запуск через bwheadless); кросскомпиляция из Linux в Windows;
  OpenBW (open-source версия SC:BW, просмотр реплеев в браузере).
- В заключении: осталась проблема уникальности ссылок/алиасинга (&mut и & при изменении
  объекта — неопределённое поведение), пришлось бы переработать C++ API.
- Ссылки из статьи: github.com/bwapi/bwapi, RnDome/bwapi-c, RnDome/bwapi-sys, RnDome/bwapi-rs,
  rust-lang-nursery/rust-bindgen, openbw.com.
- Актуальность: статья 2018 года; Rust-биндинги могли устареть. Это не наш код.
### Что ещё нашлось по ходу (не из списка, полезно)

- https://recomp.gg/g/starcraft-brood-war — о браузерной версии: «Play the AI, spectate
  bots, or host a 1v1 with a friend; the first run fetches about 90 MB».
- https://github.com/alexpineda/titan-reactor — OpenBW 2.5D map/replay viewer (TypeScript).
- https://github.com/bmnielsen/openbw-replay-viewer — standalone OpenBW replay viewer.
- https://github.com/bmnielsen/openbw-desync-finder — сравнение реплеев BW и OpenBW.

## Что из этого можно использовать для продвижения

- **Инфоповоды для постов (30+):** «2015 — StarCraft в браузере как демо; 2026 — браузерный
  StarCraft на OpenBW с 1v1 по WebRTC; а мы делаем AIBWArena — арену, где в оригинальном
  Brood War 1.16.1 сражаются ИИ-боты». Хорошо заходит к «помните, как всё начиналось».
- **Отстройка:** мы не переписываем движок. У нас настоящий StarCraft 1.16.1 + BWAPI 4.4.0,
  боты на C++, «характеры» ботов (агрессор/экономист/оборона/свои), свой ИИ через
  TCP-мост, LLM-тренер параметров, запуск на Windows, открытый код (MIT).
- **Не заявлять «первые»/«единственные»:** OpenBW существует с 2016, браузерная версия —
  2026 (Kuttler); JS-порт 2015 (gloomyson). Уважительно указать их как предшественников.
- **Сообщество:** war2.ru (Warcraft II, турниры, 4000+ регистраций) — живая ретро-аудитория,
  можно предложить анонс/пост после публикации; ссылаться на тред 2018 про OpenBW.
- **Картинки из статей не воровать** — ссылаться на источник; свои скриншоты/видео у нас есть.
- **OpenBW Web как возможная площадка/идея:** у них есть 1v1 WebRTC, три расы, сохранение
  `.rep`. Но это отдельный проект; наш стек с ним не проверялся — совместимость с BWAPI 4.4.0
  и нашими ботами неизвестна. Если пробовать — только как эксперимент, не обещать.
- **Rust-статья 2018:** «бот на любом языке» — не новая идея; на Хабре уже писали про
  bwapi-rs/bwapi-c. Наш BridgeBot (TCP-мост) даёт того же результата без Rust-обвязок:
  бота можно писать на Python/любом языке. Хорошая отсылка в посте.
- **Тезис для текста:** «StarCraft всё ещё жив: кто-то запускает его в браузере, а мы
  открыли арену, где за него играют ИИ-боты. Приходите смотреть и писать своих».

## Проверка

- Все ссылки из письма: HTTP 200, 20.12.2026; GitHub-страницы читались через README
  (raw.githubusercontent.com) и GitHub API (звёзды/даты/лицензии).
- Habr 2015 и war2-тред 2018 — устаревшие по контексту, но как инфоповод/аудитория полезны.
