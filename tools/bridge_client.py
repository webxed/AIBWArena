"""Эталонный клиент моста арены: играет простую стратегию за террана.

Запуск:
    python bridge_client.py [порт]

Клиент слушает порт (по умолчанию 7777), ждёт подключения бота-моста,
читает состояние и присылает команды.

Протокол (текстовый, строки):
    бот  -> клиент : hello arena-bridge
    бот  -> клиент : S {"frame":..,"map":[w,h],"minerals":..,"gas":..,"supply":[used,total],
                        "units":[[id,"Type",x,y],...],"enemies":[...]}
    клиент -> бот  : train <Type> | build <Type> | attack <x> <y> | move <x> <y>

Типы, которые понимает бот-мост: SCV, Marine, SupplyDepot, Barracks,
Refinery, Factory, CommandCenter.
"""

import json
import socket
import sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 7777

WORKER_CAP = 12
MARINE_TARGET = 8
ATTACK_SQUAD = 6


def log(text):
    print(text, flush=True)


def act(state, send):
    units = state.get("units", [])
    minerals = state.get("minerals", 0)
    supply_used, supply_total = state.get("supply", [0, 0])

    workers = sum(1 for u in units if u[1] == "Terran_SCV")
    marines = sum(1 for u in units if u[1] == "Terran_Marine")
    buildings = {u[1] for u in units}

    supply_left = supply_total - supply_used

    if "Terran_Barracks" not in buildings and workers >= 10 and minerals >= 150:
        log(f"build Barracks (workers={workers}, minerals={minerals})")
        send("build Barracks")
        return

    if supply_left <= 2 and minerals >= 100:
        log(f"build SupplyDepot (supply {supply_used}/{supply_total})")
        send("build SupplyDepot")
        return

    if workers < WORKER_CAP and minerals >= 50:
        log(f"train SCV (workers={workers})")
        send("train SCV")
        return

    if "Terran_Barracks" in buildings and marines < MARINE_TARGET and minerals >= 50 and supply_left >= 1:
        log(f"train Marine (marines={marines})")
        send("train Marine")
        return

    if marines >= ATTACK_SQUAD:
        enemies = state.get("enemies", [])
        if enemies:
            target = min(enemies, key=lambda e: e[2] ** 2 + e[3] ** 2)
            log(f"attack {target[1]} at {target[2]},{target[3]}")
            send(f"attack {target[2]} {target[3]}")
        else:
            w, h = state.get("map", [64, 64])
            log("attack map center (no enemies visible)")
            send(f"attack {w * 32 // 2} {h * 32 // 2}")


def main():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", PORT))
    server.listen(1)
    log(f"мост: слушаю 127.0.0.1:{PORT}, жду игру")

    conn, _ = server.accept()
    log("мост: бот подключился")
    buffer = b""

    while True:
        chunk = conn.recv(4096)
        if not chunk:
            break
        buffer += chunk
        while b"\n" in buffer:
            line, buffer = buffer.split(b"\n", 1)
            text = line.decode("utf-8", "replace").strip()
            if not text:
                continue
            if text.startswith("bye"):
                log(f"мост: игра закончилась ({text})")
                return
            if text == "hello arena-bridge":
                log("мост: рукопожатие")
                continue
            if text.startswith("S "):
                try:
                    state = json.loads(text[2:])
                except json.JSONDecodeError as exc:
                    log(f"мост: битое состояние: {exc} :: {text[:160]}")
                    continue
                log(f"мост: кадр {state.get('frame')}, минералы {state.get('minerals')}, лимит {state.get('supply')}, юнитов {len(state.get('units', []))}")
                act(state, lambda cmd: conn.sendall((cmd + "\n").encode()))

    log("мост: соединение закрыто")


if __name__ == "__main__":
    main()



