# Благодарности и лицензии сторонних компонентов

AIBWArena не входит в поставку StarCraft и сторонних библиотек. Проект
использует их как внешние зависимости; пользователь устанавливает их сам.

## StarCraft: Brood War

StarCraft, Brood War и связанные названия и изображения — собственность
Blizzard Entertainment. Игра и её файлы (Storm.dll, battle.snp, Smackw32.dll,
карты, повторы) в репозиторий и релизы AIBWArena **не входят**; нужна
собственная лицензионная копия игры 1.16.1. Название проекта — номинативное
упоминание, не аффилировано с Blizzard.

## BWAPI 4.4.0

Библиотека API для ботов StarCraft: Brood War. **LGPL-3.0**.
https://github.com/bwapi/bwapi

## bwheadless

Запуск StarCraft без окон для автоматических матчей. **CC0-1.0**.
https://github.com/tscmoo/bwheadless
В `vendor/bwheadless` лежит патченная версия (флаги `--slots`/`--minplayers`,
нужные `arena.exe`) и её исходники; см. `vendor/bwheadless/README.md`.

## Chaoslauncher и W-MODE

Запуск StarCraft 1.16.1 с плагинами и оконным режимом (W-MODE 1.02 — XeNotRoN).
Исходники Chaoslauncher: https://github.com/MasterOfChaos/Chaoslauncher
(файла лицензии в репозитории нет, поэтому в архив AIBWArena он не входит —
пользователь берёт или собирает лаунчер сам).

## ffmpeg / ffplay

Захват экрана и показ потока. ffmpeg распространяется под LGPL/GPL (в
зависимости от сборки); используется как внешняя программа.

## Python-инструменты

- `Pillow` — только для `tools/draw_diagrams.py` (лицензия HPND).

## Собственный код

Движок `arena/`, боты `bots/`, инструменты `tools/`, лаунчеры `launcher/`,
документация — MIT License, Copyright (c) 2026 Internet AI and webxed.

