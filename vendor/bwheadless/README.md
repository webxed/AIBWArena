# bwheadless (патченный) — часть поставки AIBWArena

Здесь лежит исходник и собранный `bwheadless.exe` из
[github.com/tscmoo/bwheadless](https://github.com/tscmoo/bwheadless) (CC0-1.0,
текст в `LICENSE`).

Зачем он в репозитории: апстрим-релиз v0.1 не понимает флагов `--slots` и
`--minplayers`, которые `arena.exe` передаёт хосту матча. Без этого патча
`arena match` в свежей установке не запускает игру (bwheadless пишет
`error: invalid argument '--slots'`).

Что добавлено к исходнику: разбор `--slots N` и `--minplayers N` в `main.cpp`
(см. `opt_slots`, `players_count`, `--slots`, `--minplayers`).

- Собран под Win32/Release (см. `bwheadless.vcxproj`).
- `bwheadless.exe` в этой папке — тот самый патченный билд (184 320 байт).
- `tools/pack.ps1` кладёт его в архив (`tools\bwheadless\bwheadless.exe`),
  `tools/install.ps1` — в `<Dir>\tools\bwheadless\`.
- Пересобрать: открыть `bwheadless.vcxproj` в Visual Studio / MSBuild (Win32).
