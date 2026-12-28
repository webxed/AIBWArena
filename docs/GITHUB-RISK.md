# GitHub и ссылки на StarCraft: оценка риска (20.12.2026)

> Не юридическая консультация. Это разбор публичных правил GitHub и известных кейсов,
> чтобы принять решение до публикации. По спорным вопросам — к юристу.

> **Решение (20.12.2026):** ссылки на сборки игры и наше зеркало вынесены из репозитория
> в отдельный md вне git; в README/INSTALL/AGENTS ссылок на игру больше нет,
> `install.ps1` игру не скачивает. Раздел «Что сейчас в нашем репозитории» ниже —
> состояние на момент исследования (до чистки).
## Короткий ответ

**Да, GitHub может закрыть доступ к репозиторию или аккаунту.** Для этого не нужен суд:
достаточно жалобы правообладателя по DMCA или применения GitHub Acceptable Use Policies
(GitHub сам решает, что нарушает его правила).

- Прямой прецедент есть: в 2015 году Blizzard (через Irdeto USA) подала DMCA на
  HTML5-порт StarCraft — GitHub удалил репозиторий и 50 форков. Но там **в репо лежали
  ассеты Blizzard** (графика, код игры), а не просто ссылки.
- Голые ссылки на внешние ресурсы — зона меньшего, но не нулевого риска: GitHub обычно
  не принимает DMCA на URL как таковые («URLs and domain names are generally not
  copyrightable»), но AUP запрещает «содействие» нарушению и даёт GitHub широкое
  усмотрение.
- **Наш главный риск — не ссылки, а наше собственное зеркало `Starcraft_1161.7z`
  на Яндекс.Диске** (пароль `AIBWArena`), которое рекламируется в README/INSTALL/AGENTS:
  мы не ссылаемся, а сами распространяем копию игры (полученную из zip Dave Churchill;
  в исходном zip была iCCup-обвязка, в т.ч. `nocd1151.bwl`). Это уже не «ссылка»,
  а раздача + возможно обход технических мер защиты.

## Что говорят правила GitHub

### GitHub Terms of Service (ред. 27.04.2026), раздел F. Copyright Infringement and DMCA Policy

- Правообладатель может пожаловаться через DMCA-форму/ copyright@github.com;
- «We will terminate accounts of repeat infringers» — повторные нарушения ведут к
  прекращению аккаунта.
- https://docs.github.com/en/site-policy/github-terms/github-terms-of-service

### Acceptable Use Policies, §3 Intellectual Property

Дословно (перевод наш): «Мы не разрешаем контент или деятельность на GitHub, которая:
нарушает любые права собственности любой стороны, включая патенты, товарные знаки,
коммерческую тайну, авторские права…; незаконно распространяет неавторизованные
лицензионные ключи, ПО для их генерации или ПО для обхода проверки лицензионных
ключей…»
- https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies

### DMCA Takedown Policy — как это работает

- GitHub получает жалобу, пересылает её владельцу репо.
- Если жалоба alleges infringement **всего репозитория/пакета** — GitHub «skip to Step 6
  and disable the entire repository or package expeditiously» (сразу отключает).
- Иначе даёт **примерно 1 рабочий день** удалить/исправить указанные файлы; не сделал —
  репозиторий отключают. Правообладатель может прислать уточнённую жалобу повторно.
- Отключённый репозиторий можно восстановить через **counter-notice**; если правообладатель
  не подаст иск в течение 10–14 дней, GitHub включает контент обратно (но можно и получить
  иск — это явно написано в политике).
- **Repeated Infringement**: «It is the policy of GitHub, in appropriate circumstances and
  in its sole discretion, to disable and/or terminate the accounts of users who may
  infringe upon the copyrights or other intellectual property rights of GitHub or
  others.» — т.е. отключение аккаунта при повторных случаях.
- https://docs.github.com/en/site-policy/content-removal-policies/dmca-takedown-policy

### Guide to Submitting a DMCA Takedown Notice

- DMCA принимают только за **охраняемые авторским правом произведения**; «URLs and
  domain names are generally not copyrightable».
- Нужно указать конкретное произведение и URL материала, который якобы нарушает
  (или конкретные файлы/строки).
- «GitHub Isn't The Judge»: GitHub «exercises little discretion» — проверяет в основном
  соответствие жалобы требованиям DMCA; спорят потом стороны (и суды).
- GitHub **не отключает форки автоматически** вместе с родительским репо; правообладатель
  должен перечислить каждый форк отдельно.
- https://docs.github.com/en/site-policy/content-removal-policies/guide-to-submitting-a-dmca-takedown-notice

### Что это значит на практике

- GitHub не проводит предварительную модерацию; репозиторий живёт, пока нет жалобы/проверки.
- Но жалоба (DMCA или AUP) может привести к отключению как отдельных файлов, так и всего
  репозитория — решение принимает GitHub, без суда.
- Повторные жалобы/нарушения — риск блокировки аккаунта (ToS).

## Прецедент: Blizzard vs HTML5 StarCraft (2015)

- 2 октября 2015 года Irdeto USA, Inc. (партнёр Blizzard по защите прав) подала в GitHub
  DMCA-жалобу на репозиторий `gloomyson/StarCraft` (HTML5-версия StarCraft) и 50 форков.
- Текст жалобы: Blizzard «performed a review of 50 forks… confirmed that all 50 contain
  artwork assets created by Blizzard for the game Starcraft»; «This repository is a
  blatant, direct, literal copy of the StarCraft software and is disturbing source code
  and artwork assets owned by Blizzard without permission».
- Итог: репозиторий удалён (GitHub DMCA repo, публикации TorrentFreak/BNETDocs). Автор
  Ryuta говорил, что вместе с ассетами удалили и весь его JS-код, который он писал сам.
- Это было про **реальные файлы Blizzard в репозитории**, а не про ссылки. Урок: если
  в репо лежат ассеты/код игры — реакция быстрая, сносят целиком, включая авторский код.
- DMCA-текст (копия в форке github/dmca): https://raw.githubusercontent.com/EgoDevPrime/dmca/master/2015-10-02-Blizzard.md
- Разбор: https://bnetdocs.org/news/101/blizzard-nukes-popular-html5-version-of-starcraft-game (со ссылкой на TorrentFreak)

## Что было в репозитории на момент исследования (проверено 20.12.2026, до чистки)

- В git нет файлов игры: из исполняемых/данных — только `vendor/bwheadless/bwheadless.exe`
  (CC0, свой патч). `.mpq/.scx/.rep/.smk/.wav` — нет; в истории объектов тоже не видно.
- В README.md (стр. 128–132), README.ru.md (126–130), INSTALL.md (8), AGENTS.md (148, 154–158)
  есть ссылки на сборки/зеркала игры: сторонний хост (URL удалён),
  гайд-сайт (URL удалён), MEGA-папка и **наше** зеркало на Яндекс.Диске
  Яндекс.Диск (URL удалён) (`Starcraft_1161.7z`, пароль `AIBWArena`).
- `tools/install.ps1` (строка 33) сам скачивает игру с сторонний хост (URL удалён)
  (и упоминает wikidot в сообщении).
- В README есть дисклеймер: StarCraft: Brood War — торговая марка и собственность
  Blizzard; проект не аффилирован с Blizzard. В CREDITS — тоже.
- Наше зеркало сделано из `Starcraft_1161.zip` (Dave Churchill). В исходном zip — обвязка
  iCCup: `Launcher.exe`, `InstCC.exe`, `icc*.icc`, `w3lh.dll`, `Chaosplugin.bwl`,
  `nocd1151.bwl`, `RepAnalyser.dll`, `APM_check`, `SETUP.EXE`, `unins000.exe` и т.д.
  `nocd1151.bwl`/`w3lh.dll` — это уже потенциально про обход защиты.

## Оценка риска по элементам

| Что | Риск | Почему |
| --- | --- | --- |
| Файлы игры в репозитории/истории | нет сейчас | Проверено: ассетов Blizzard в git нет; только свой bwheadless.exe (CC0) |
| **Своё зеркало `Starcraft_1161.7z` на Я.Диске + пароль в README** | **высокий** | Мы сами публикуем копию игры; это уже не ссылка, а распространение; в архиве возможен nocd/iCCup |
| Ссылки на сторонние сборки: Dave Churchill, MEGA, wikidot, Я.Диск | **высокий/средний** | Могут посчитать содействием нарушению; жалоба на голую ссылку спорнее, но AUP шире, и GitHub вправе отключить репо. Гарантий нет |
| `install.ps1` автоматически качает игру с сторонний хост | **средний/высокий** | Установщик нашего проекта сам загружает чужую сборку StarCraft |
| Официальная раздача Blizzard (StarCraft Anthology через Battle.net) | низкий | Blizzard официально сделала StarCraft/Brood War бесплатными для скачивания (не для перераспространения). Поддержка: https://us.support.blizzard.com/en/help/article/34775 |
| Код проекта (MIT), bwheadless (CC0), BWAPI (LGPL-3.0) | низкий | При соблюдении лицензий; лицензии указаны в репо |
| Названия StarCraft/Brood War, скриншоты/видео | низкий/средний | Товарные знаки — при честном упоминании и дисклеймере; видео — как обзор, не как раздача ассетов; в git их нет |

Важно: «бесплатно скачать у Blizzard» ≠ «можно свободно распространять». Original
StarCraft стал free-as-in-beer (2017), но права остаются у Blizzard и EULA не даёт
права перевыкладывать файлы. Источник: https://arstechnica.com/gaming/2017/04/original-starcraft-is-finally-free-as-in-beer-after-delayed-patch/

## Что рекомендую сделать до публикации на GitHub

1. **Убрать наше зеркало** `Starcraft_1161.7z` (ссылку, пароль и сам файл с Я.Диска).
   Это главный риск: мы распространяем игру, а не «ссылаемся на старкрафт».
2. **Убрать из README/INSTALL/AGENTS все ссылки на сторонние копии игры**
   (сторонний хост, MEGA, гайд-сайт). Оставить: «нужна своя лицензионная
   копия StarCraft: Brood War 1.16.1; проект не распространяет игру»; при желании —
   ссылка на официальную страницу StarCraft/Battle.net (StarCraft Anthology).
   Учесть: официальная бесплатная сборка — новее 1.16.1, для BWAPI 4.4.0 нужна именно
   1.16.1 (пользователь ищет её сам).
3. **Поправить `tools/install.ps1`**: убрать автоскачивание игры с сторонний хост;
   только `-GameDir` (своя копия) или понятная ошибка «положи игру сам».
4. В README/CREDITS оставить дисклеймер (не аффилированы с Blizzard; StarCraft/Brood War —
   товарные знаки Blizzard; файлы игры не входят и не распространяются).
5. Если ссылки уже коммитились — при желании переписать историю (`git filter-repo`),
   чтобы старые ссылки/упоминания не торчали; хотя DMCA смотрит на актуальный снимок,
   чистка истории снижает шанс автоматических сканеров.
6. Если придёт DMCA — не игнорировать: у нас ~1 рабочий день на удаление указанного
   файла/строк; либо удалить, либо counter-notice. Помнить про повторные нарушения →
   блокировка аккаунта.
7. Сделать зеркало кода на GitLab/Codeberg (страховка от отключения на GitHub) — но это
   не защита от авторского права; ссылки на игру там тоже не стоит давать.
8. До чистки **не пушить** и не давать публичных ссылок на репозиторий (сейчас так и есть).

## Вывод

- Репозиторий с нашим кодом, ботами и docs без файлов игры — уязвим слабее; главный
  риск — ссылки/зеркала игры.
- Полностью безопасным себя считать нельзя: GitHub может отключить репозиторий по
  жалобе правообладателя; повторы — риск для аккаунта.
- После удаления ссылок на неофициальные копии и своего зеркала риск резко снижается;
  оставлять «просто ссылки» — сознательный риск, а не норма.

## Источники

- GitHub ToS: https://docs.github.com/en/site-policy/github-terms/github-terms-of-service
- GitHub AUP: https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies
- GitHub DMCA Takedown Policy: https://docs.github.com/en/site-policy/content-removal-policies/dmca-takedown-policy
- GitHub Guide to Submitting a DMCA Takedown Notice: https://docs.github.com/en/site-policy/content-removal-policies/guide-to-submitting-a-dmca-takedown-notice
- Blizzard/Irdeto DMCA 2015 (текст): https://raw.githubusercontent.com/EgoDevPrime/dmca/master/2015-10-02-Blizzard.md
- BNETDocs о том же: https://bnetdocs.org/news/101/blizzard-nukes-popular-html5-version-of-starcraft-game
- Официальная бесплатная StarCraft Anthology: https://us.support.blizzard.com/en/help/article/34775
- Ars Technica о free-as-in-beer: https://arstechnica.com/gaming/2017/04/original-starcraft-is-finally-free-as-in-beer-after-delayed-patch/
