# Клиент моста, управляемый локальной LLM (OpenAI-совместимый сервер).
#
#   python llm_client.py 7777
#   arena.exe ai --ai-a ArenaBot.dll --timeout 6
#
# Бот сам подключается к 127.0.0.1:7777, шлёт состояние "S {...}" и ждёт команды:
#   train <Тип> | build <Тип> | attack x y | move x y | quit
# Клиент спрашивает модель и присылает одну команду. Ответ модели — одна строка.

import json
import os
import re
import socket
import sys
import time
import urllib.request

HOST = "127.0.0.1"
BASE = os.environ.get("ARENA_LLM_BASE", "http://127.0.0.1:8090/v1")
MODEL = os.environ.get("ARENA_MODEL", "qwen4-35b-a3b-ud-iq4_xs")
# Пауза между запросами к модели, секунды: игра идёт быстрее, чем отвечает модель
COOLDOWN = float(os.environ.get("ARENA_LLM_COOLDOWN", "5.0"))

SYSTEM = """Ты — командир терранов в StarCraft: Brood War. Против тебя бот-противник.
Каждый ход ты видишь состояние своей базы и должен отдать РОВНО ОДНУ команду.

Доступные команды (ответ — одна строка, ничего больше):
  train SCV            — Nexus/Command Center строит рабочего
  train Marine         — казарма строит морпеха
  build SupplyDepot    — +8 к лимиту (нужно, когда свободного лимита мало)
  build Barracks       — казарма (нужна для морпехов)
  build Refinery       — газ (для продвинутых юнитов)
  build Factory        — завод (нужен для танков)
  build CommandCenter  — второй ЦУ
  attack X Y           — все боевые юниты идут в точку (X,Y)
  move X Y             — все юниты идут в точку
  quit                 — сдаться

Тактика:
1. Сначала экономика: рабочих доведи до 12-14 (train SCV), следи за лимитом:
   свободный лимит <= 2 — сразу build SupplyDepot.
2. Затем build Barracks (150 минералов), после неё постоянно train Marine.
3. Когда морпехов 6 и больше — attack на базу врага (координаты enemy_base есть
   в состоянии). Если враг пришёл к тебе — attack на его ближайший юнит.
4. Не трать минералы впустую: если команда не проходит (мало денег/лимит),
   в следующем ходу выбери другую.
5. Координаты — в пикселях, как в состоянии: база врага, видимые враги.

Отвечай ТОЛЬКО командой, одной строкой. Например: train SCV"""

ALLOWED_PREFIX = ("train ", "build ", "attack ", "move ", "quit")


def world_text(state):
    """Состояние в виде текста, понятного модели."""
    units = state.get("units", [])
    enemies = state.get("enemies", [])
    counts = {}
    for _uid, kind, _x, _y in units:
        counts[kind] = counts.get(kind, 0) + 1
    enemy_counts = {}
    for _uid, kind, _x, _y in enemies:
        enemy_counts[kind] = enemy_counts.get(kind, 0) + 1

    supply = state.get("supply", [0, 0])
    free = supply[1] - supply[0]
    lines = [
        f"Кадр: {state.get('frame')}",
        f"Карта: {state.get('map')}",
        f"Минералы: {state.get('minerals')}, газ: {state.get('gas', 0)}",
        f"Лимит: {supply[0]}/{supply[1]} (свободно {free})",
    ]

    def fmt(mapping):
        if not mapping:
            return "нет"
        return ", ".join(f"{kind} x{n}" for kind, n in sorted(mapping.items()))

    lines.append("Мои юниты: " + fmt(counts))

    # Свои здания с координатами — модель может атаковать от их имени
    buildings = {}
    for _uid, kind, x, y in units:
        if kind in ("Terran_Command_Center", "Terran_Barracks", "Terran_Factory",
                    "Terran_Supply_Depot", "Terran_Refinery"):
            buildings.setdefault(kind, []).append((x, y))
    parts = []
    for kind, positions in buildings.items():
        positions.sort()
        coords = "; ".join(f"{x},{y}" for x, y in positions[:6])
        parts.append(f"{kind}: {coords}")
    if parts:
        lines.append("Мои здания (x,y): " + " | ".join(parts))

    lines.append("Видимые враги: " + fmt(enemy_counts))
    if enemies:
        nearest = "; ".join(f"{kind}@{x},{y}" for _uid, kind, x, y in enemies[:8])
        lines.append("Враги (x,y): " + nearest)

    enemy_start = state.get("enemy_start", [0, 0])
    lines.append(f"База врага (enemy_base): {enemy_start[0]},{enemy_start[1]}")

    # Юниты без зданий — чтобы модель видела, сколько у неё армии
    army = counts.get("Terran_Marine", 0) + counts.get("Terran_Firebat", 0)
    lines.append(f"Морпехов: {army}")
    return "\n".join(lines)


def ask_model(text):
    payload = {
        "model": MODEL,
        "stream": False,
        "temperature": 0.2,
        "max_tokens": 400,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": text},
        ],
    }
    req = urllib.request.Request(
        f"{BASE}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as response:
        body = json.loads(response.read().decode("utf-8"))
    message = body.get("choices", [{}])[0].get("message", {})
    content = message.get("content", "") or ""
    if not content.strip():
        content = message.get("reasoning_content", "") or ""
    return content.strip()


def pick_command(text):
    # Модель может ответить лишним — берём первую строку, которая похожа на команду
    for line in text.splitlines():
        line = line.strip().strip("`").strip()
        line = re.sub(r"^[-*•]\s*", "", line)
        line = line.strip('"').strip()
        if line.lower().startswith(ALLOWED_PREFIX):
            return line
    return None


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 7777
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, port))
    server.listen(1)
    print(f"мост-LLM: слушаю {HOST}:{port}, модель {MODEL} ({BASE})", flush=True)

    conn, addr = server.accept()
    print(f"мост-LLM: бот подключился {addr}", flush=True)
    reader = conn.makefile("r", encoding="utf-8", newline="\n")

    last_ask = 0.0
    last_command = "train SCV"
    asked = 0
    history = []
    rejected = 0

    for line in reader:
        line = line.strip()
        if not line:
            continue
        if line.startswith("hello"):
            print(f"мост-LLM: рукопожатие: {line}", flush=True)
            continue
        if line.startswith("bye"):
            print(f"мост-LLM: конец игры: {line}", flush=True)
            break
        if not line.startswith("S "):
            continue

        now = time.time()
        if now - last_ask < COOLDOWN:
            continue
        last_ask = now

        try:
            state = json.loads(line[2:])
        except json.JSONDecodeError:
            continue

        text = world_text(state)
        if history:
            text += "\nТвои последние команды: " + "; ".join(history[-6:])
        if rejected:
            text += f"\nЗамечание: прошлые команды не прошли {rejected} раз — не хватает денег, лимита или рабочего"
            rejected = 0

        started = time.time()
        try:
            answer = ask_model(text)
        except Exception as error:  # noqa: BLE001
            print(f"мост-LLM: ошибка модели: {error}", flush=True)
            continue
        spent = time.time() - started
        command = pick_command(answer)
        asked += 1
        if command is None:
            print(f"мост-LLM: кадр {state.get('frame')}: модель ответила {answer[:80]!r} — пропуск", flush=True)
            rejected += 1
            continue
        if command != last_command:
            print(
                f"мост-LLM: кадр {state.get('frame')}: {command} "
                f"(модель {spent:.1f} с, запрос {asked})",
                flush=True,
            )
        history.append(command)
        last_command = command
        conn.sendall((command + "\n").encode("utf-8"))

    print(f"мост-LLM: запросов к модели: {asked}", flush=True)
    conn.close()


if __name__ == "__main__":
    main()
