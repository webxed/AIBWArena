# Клиент моста, управляемый локальной LLM (OpenAI-совместимый сервер).
#
#   python llm_client.py 7777
#   arena.exe ai --ai-a IdleBot.dll --timeout 8
#
# Системная инструкция для модели — docs/LOCAL-MODEL-PLAY.md
# (путь можно переопределить переменной ARENA_LLM_PROMPT).
#
# Бот сам подключается к 127.0.0.1:7777, шлёт состояние "S {...}" и ждёт команды:
#   train <Тип> | build <Тип> | attack x y | move x y | quit
# Клиент спрашивает модель и присылает одну команду. Ответ модели — одна строка.
# Повторяющиеся команды не подавляются: каждый ответ модели отправляется боту.
# Запрос всегда строится по самому свежему состоянию, даже если модель отвечала долго.

import json
import math
import os
import re
import select
import socket
import sys
import time
import urllib.request

HOST = "127.0.0.1"
BASE = os.environ.get("ARENA_LLM_BASE", "http://127.0.0.1:8090/v1")
MODEL = os.environ.get("ARENA_MODEL", "qwen4-35b-a3b-ud-iq4_xs")
# Пауза между запросами к модели, секунды: игра идёт быстрее, чем отвечает модель
COOLDOWN = float(os.environ.get("ARENA_LLM_COOLDOWN", "5.0"))
PROMPT_PATH = os.environ.get(
    "ARENA_LLM_PROMPT",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "LOCAL-MODEL-PLAY.md"),
)

FALLBACK_SYSTEM = """Ты — командир терранов в StarCraft: Brood War. Отвечай РОВНО ОДНОЙ строкой-командой, без пояснений.
Доступные команды: train SCV | train Marine | build SupplyDepot | build Barracks | build CommandCenter | attack X Y | move X Y.
Координаты X,Y — целые числа в пикселях (1 тайл = 32 пикселя). Регистр названий важен: SCV, Marine, SupplyDepot, Barracks, CommandCenter.
Тактика: строй SCV до 12; когда свободного лимита <= 2 — build SupplyDepot; на 9+ SCV построй Barracks (150 минералов);
затем постоянно train Marine; с 6+ морпехами — attack на ближайшего видимого врага, иначе на enemy_base; повторяй attack после подхода подкреплений.
Не используй build Refinery, build Factory, train других юнитов и quit — в текущем мосте они бесполезны или не поддерживаются.
Не помнишь прошлые ходы, кроме строки 'Твои последние команды'. Всегда выводи только одну команду."""


def load_system_prompt():
    try:
        with open(PROMPT_PATH, "r", encoding="utf-8") as handle:
            text = handle.read().strip()
        if text:
            return text
    except OSError:
        pass
    return FALLBACK_SYSTEM


SYSTEM = load_system_prompt()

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

    # Свои здания с координатами
    buildings = {}
    for _uid, kind, x, y in units:
        if kind in (
            "Terran_Command_Center",
            "Terran_Barracks",
            "Terran_Factory",
            "Terran_Supply_Depot",
            "Terran_Refinery",
            "Terran_Academy",
            "Terran_Bunker",
        ):
            buildings.setdefault(kind, []).append((x, y))
    parts = []
    for kind, positions in buildings.items():
        positions.sort()
        coords = "; ".join(f"{x},{y}" for x, y in positions[:6])
        parts.append(f"{kind}: {coords}")
    if parts:
        lines.append("Мои здания (x,y): " + " | ".join(parts))

    base = next(((x, y) for _uid, kind, x, y in units if kind == "Terran_Command_Center"), None)
    if base:
        lines.append(f"Твоя база (Command Center): {base[0]},{base[1]}")

    lines.append("Видимые враги: " + fmt(enemy_counts))
    if enemies:
        nearest = "; ".join(f"{kind}@{x},{y}" for _uid, kind, x, y in enemies[:8])
        lines.append("Враги (x,y): " + nearest)
        if base:
            near_enemy = min(enemies, key=lambda e: (e[2] - base[0]) ** 2 + (e[3] - base[1]) ** 2)
            distance = int(math.hypot(near_enemy[2] - base[0], near_enemy[3] - base[1]))
            lines.append(
                f"Ближайший враг к базе: {near_enemy[1]}@{near_enemy[2]},{near_enemy[3]} (~{distance} пикселей)"
            )

    enemy_start = state.get("enemy_start", [0, 0])
    lines.append(f"База врага (enemy_base): {enemy_start[0]},{enemy_start[1]}")

    lines.append(f"Морпехов: {counts.get('Terran_Marine', 0)}")
    lines.append(
        "Сводка: "
        f"SCV={counts.get('Terran_SCV', 0)}, "
        f"морпехов={counts.get('Terran_Marine', 0)}, "
        f"казарм={counts.get('Terran_Barracks', 0)}, "
        f"депо={counts.get('Terran_Supply_Depot', 0)}, "
        f"свободно лимита={free}"
    )
    return "\n".join(lines)


def ask_model(text):
    payload = {
        "model": MODEL,
        "stream": False,
        "temperature": 0.2,
        "max_tokens": 800,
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
    print(f"мост-LLM: инструкция: {PROMPT_PATH}", flush=True)

    conn, addr = server.accept()
    print(f"мост-LLM: бот подключился {addr}", flush=True)

    buffer = b""
    latest_state = None
    state_seq = 0
    last_asked_seq = 0
    last_ask = 0.0
    asked = 0
    history = []
    rejected = 0
    closed = False

    def handle_line(text):
        nonlocal latest_state, state_seq, closed
        if not text:
            return
        if text.startswith("hello"):
            print(f"мост-LLM: рукопожатие: {text}", flush=True)
        elif text.startswith("bye"):
            print(f"мост-LLM: конец игры: {text}", flush=True)
            closed = True
        elif text.startswith("S "):
            try:
                latest_state = json.loads(text[2:])
            except json.JSONDecodeError:
                return
            state_seq += 1

    while not closed:
        # Забираем всё, что уже пришло от бота, и оставляем только самое свежее состояние.
        # Это важно, если модель отвечает медленно и за время ответа накопилось много кадров.
        while True:
            readable, _, _ = select.select([conn], [], [], 0)
            if not readable:
                break
            chunk = conn.recv(65536)
            if not chunk:
                closed = True
                break
            buffer += chunk
            while b"\n" in buffer:
                raw, buffer = buffer.split(b"\n", 1)
                handle_line(raw.decode("utf-8", "replace").strip())
        if closed:
            break

        now = time.time()
        if (
            latest_state is None
            or state_seq == last_asked_seq
            or now - last_ask < COOLDOWN
        ):
            time.sleep(0.05)
            continue

        last_ask = now
        last_asked_seq = state_seq
        state = latest_state
        text = world_text(state)
        if history:
            text += "\nТвои последние команды: " + "; ".join(history[-6:])
        if rejected:
            text += (
                "\nЗамечание: в прошлом ответе не было ни одной распознанной команды — "
                "выведи ровно одну строку-команду из списка."
            )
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
            print(
                f"мост-LLM: кадр {state.get('frame')}: модель ответила {answer[:80]!r} — пропуск",
                flush=True,
            )
            rejected += 1
            continue
        print(
            f"мост-LLM: кадр {state.get('frame')}: {command} "
            f"(модель {spent:.1f} с, запрос {asked})",
            flush=True,
        )
        history.append(command)
        try:
            conn.sendall((command + "\n").encode("utf-8"))
        except OSError as error:
            print(f"мост-LLM: не удалось отправить команду: {error}", flush=True)
            break

    print(f"мост-LLM: запросов к модели: {asked}", flush=True)
    try:
        conn.close()
    except OSError:
        pass


if __name__ == "__main__":
    main()
