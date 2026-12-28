# Тренер ботов: модель смотрит матчи и подбирает параметры для любой расы.
#
#   python train_bot.py --race protoss --rounds 3
#   python train_bot.py --race zerg    --rounds 3 --opponent ProtossBot.dll
#   python train_bot.py --race arena   --rounds 3
#
# Бот читает параметры из bwapi-data/results/bot_params_<раса>.txt.
# Модель — локальный OpenAI-совместимый сервер (ARENA_LLM_BASE, по умолчанию http://127.0.0.1:8090/v1).

import argparse
import glob
import json
import os
import re
import subprocess
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.environ.get("ARENA_LLM_BASE", "http://127.0.0.1:8090/v1")
MODEL = os.environ.get("ARENA_MODEL", "qwen4-35b-a3b-ud-iq4_xs")

def find_arena():
    """arena.exe лежит в корне установки или в arena/target/release (сборка из репо)."""
    for p in (os.path.join(ROOT, "arena.exe"),
              os.path.join(ROOT, "arena", "target", "release", "arena.exe")):
        if os.path.exists(p):
            return p
    return os.path.join(ROOT, "arena.exe")

ARENA = os.environ.get("ARENA_EXE") or find_arena()
REPORTS = os.environ.get("SC_RUN_DIR", os.path.join(ROOT, "matches"))
RESULTS = os.environ.get("SC_RESULTS_DIR", r"C:\Program Files (x86)\Starcraft\bwapi-data\results")

RACES = {
    "protoss": {
        "bot": "ProtossBot.dll",
        "race": "Protoss",
        "params": "bot_params_protoss.txt",
        "limits": {
            "probe_cap": (16, 24),
            "zealot_squad": (4, 10),
            "cannons": (1, 3),
            "gateways": (2, 4),
            "supply_low": (2, 6),
            "attack_frame": (5400, 10800),
        },
        "defaults": {
            "probe_cap": 18,
            "zealot_squad": 6,
            "cannons": 2,
            "gateways": 3,
            "supply_low": 4,
            "attack_frame": 7200,
        },
        "meaning": (
            "ЭПОХА РАЗВИТИЯ: атака не раньше attack_frame 5400 (≈86 с при 63 fps), "
            "настоящее сражение ближе к 10800 (≈171 с). "
            "probe_cap: сколько проб растёт; zealot_squad: с какого числа зилотов+драгунов атака; "
            "cannons: сколько фотонных пушек у базы (1-3, минимум одна); gateways: сколько врат; "
            "supply_low: при каком свободном лимите пилон; "
            "ассимилятор, ядро и драгуны строятся автоматически после форжа (газ качают 3 пробы)."
        ),
    },
    "zerg": {
        "bot": "ZergBot.dll",
        "race": "Zerg",
        "params": "bot_params_zerg.txt",
        "limits": {
            "drone_cap": (12, 20),
            "ling_squad": (8, 16),
            "hatchery_max": (1, 2),
            "ling_cap": (20, 36),
            "attack_frame": (5400, 10800),
            "sunken": (1, 3),
            "spore": (0, 2),
            "hydras": (0, 10),
        },
        "defaults": {
            "drone_cap": 16,
            "ling_squad": 12,
            "hatchery_max": 1,
            "ling_cap": 28,
            "attack_frame": 7200,
            "sunken": 2,
            "spore": 1,
            "hydras": 6,
        },
        "meaning": (
            "ЭПОХА РАЗВИТИЯ: атака не раньше attack_frame 5400 (≈86 с при 63 fps), "
            "развитие до 10800 (≈171 с). "
            "drone_cap: сколько дронов растёт; ling_squad: с какого числа зерглингов+гидралисков атака; "
            "hatchery_max: сколько хатчери строит; ling_cap: лимит зерглингов; "
            "attack_frame: кадр начала атаки (5400 ≈ 86 с при 63 fps); "
            "sunken: солнечные колонии у базы (1-3, минимум одна); "
            "spore: споровые колонии (0-2, нужен эволюционный зал); "
            "hydras: сколько гидралисков (0-10; Extractor → Lair → Hydralisk Den строятся автоматически)."
        ),
    },
    "arena": {
        "bot": "ArenaBot.dll",
        "race": "Terran",
        "params": "bot_params_arena.txt",
        "limits": {"worker_cap": (12, 24), "attack_squad": (6, 14), "attack_frame": (5400, 10800),
                   "bunkers": (1, 2), "turrets": (1, 2), "tanks": (0, 4), "vultures": (0, 4)},
        "defaults": {"worker_cap": 18, "attack_squad": 10, "attack_frame": 7200,
                     "bunkers": 1, "turrets": 1, "tanks": 2, "vultures": 2},
        "meaning": (
            "ЭПОХА РАЗВИТИЯ: атака не раньше attack_frame 5400 (≈86 с при 63 fps), "
            "развитие до 10800 (≈171 с). "
            "worker_cap: сколько рабочих; attack_squad: с какого числа боевых юнитов атака; "
            "attack_frame: кадр начала атаки; "
            "bunkers: бункеры у базы (1-2, минимум 1 — пехота занимает бункер при обороне); "
            "turrets: зенитные турели (1-2, минимум 1); "
            "tanks: осадные танки (0-4); vultures: вulture (0-4); "
            "Refinery, Factory, Machine Shop строятся автоматически."
        ),
    },
    "rush": {
        "bot": "RushBot.dll",
        "race": "Terran",
        "params": "bot_params_rush.txt",
        "limits": {"worker_cap": (12, 22), "attack_squad": (6, 14), "attack_frame": (5400, 10800),
                   "bunkers": (1, 2), "turrets": (1, 2), "tanks": (0, 4), "vultures": (0, 4)},
        "defaults": {"worker_cap": 16, "attack_squad": 10, "attack_frame": 7200,
                     "bunkers": 1, "turrets": 1, "tanks": 2, "vultures": 2},
        "meaning": (
            "ЭПОХА РАЗВИТИЯ: атака не раньше attack_frame 5400 (≈86 с при 63 fps), "
            "развитие до 10800 (≈171 с). "
            "worker_cap: сколько рабочих; attack_squad: с какого числа боевых юнитов атака; "
            "attack_frame: кадр начала атаки; "
            "bunkers: бункеры у базы (1-2, минимум 1 — пехота занимает бункер при обороне); "
            "turrets: зенитные турели (1-2, минимум 1); "
            "tanks: осадные танки (0-4); vultures: вulture (0-4); "
            "Refinery, Factory, Machine Shop строятся автоматически."
        ),
    },
}


def load_params(race):
    config = RACES[race]
    params = dict(config["defaults"])
    path = os.path.join(RESULTS, config["params"])
    if os.path.exists(path):
        for line in open(path, encoding="utf-8", errors="replace"):
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            try:
                value = int(value.strip())
            except ValueError:
                continue
            if key in params:
                params[key] = value
    return params


def save_params(race, params):
    path = os.path.join(RESULTS, RACES[race]["params"])
    with open(path, "w", encoding="utf-8") as handle:
        for key, value in params.items():
            handle.write(f"{key}={value}\n")


def read_key(name, key):
    try:
        text = open(os.path.join(RESULTS, name), encoding="utf-8", errors="replace").read()
    except OSError:
        return 0
    match = re.search(rf"^{key}=(\d+)", text, re.MULTILINE)
    return int(match.group(1)) if match else 0


def newest(pattern):
    files = glob.glob(pattern)
    return max(files, key=os.path.getmtime) if files else None


def run_match(race, opponent, opponent_race, timeout):
    config = RACES[race]
    subprocess.run(
        [ARENA, "match", "--ai-a", config["bot"], "--race-a", config["race"],
         "--ai-b", opponent, "--race-b", opponent_race, "--timeout", str(timeout)],
        check=False,
        capture_output=True,
        text=True,
        errors="replace",
    )
    report = newest(os.path.join(REPORTS, "match-*.md"))
    if report is None:
        return None, 0
    text = open(report, encoding="utf-8", errors="replace").read()
    match = re.search(r"^- победитель: (.*)$", text, re.MULTILINE)
    winner = match.group(1).strip() if match else "не определён"
    match = re.search(r"^- длительность: (\d+) с", text, re.MULTILINE)
    duration = int(match.group(1)) if match else 0
    return winner, duration


SYSTEM_TEMPLATE = """Ты — тренер бота ({race}) в StarCraft: Brood War. Бот играет сам,
ты меняешь только его числовые параметры. Отвечай ТОЛЬКО JSON-объектом с ключами:
{keys}

{meaning}

Диапазоны: {ranges}.

Если бот проиграл — ищи причину в состояниях: мало армии → атака слишком поздно
или мало производства; мало рабочих → экономика; нет защиты → пушки/оборона.
Меняй 1-2 параметра за раз, не ломай то, что работает. Без пояснений, только JSON."""


def ask_model(race, params, winner, duration, workers, army, buildings, history):
    config = RACES[race]
    keys = ", ".join(config["limits"])
    ranges = ", ".join(f"{key} {low}-{high}" for key, (low, high) in config["limits"].items())
    system = SYSTEM_TEMPLATE.format(
        race=config["race"],
        keys=keys,
        meaning=config["meaning"],
        ranges=ranges,
    )
    prompt = (
        f"Параметры бота: {json.dumps(params)}\n"
        f"Победитель: {winner}. Длительность: {duration} с.\n"
        f"Что осталось у бота в конце: рабочих {workers}, армии {army}, зданий {buildings}.\n"
        f"Предыдущие попытки: {json.dumps(history) if history else 'нет'}.\n"
        "Предложи новые параметры одним JSON."
    )
    payload = {
        "model": MODEL,
        "stream": False,
        "temperature": 0.3,
        "max_tokens": 400,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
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
    return (message.get("content") or message.get("reasoning_content") or "").strip()


def parse_json(text, known):
    best = None
    for match in re.finditer(r"\{[^{}]*\}", text, re.DOTALL):
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and any(key in data for key in known):
            best = data
    return best


def clamp(race, params):
    result = {}
    for key, (low, high) in RACES[race]["limits"].items():
        try:
            value = int(params.get(key, RACES[race]["defaults"][key]))
        except (TypeError, ValueError):
            value = RACES[race]["defaults"][key]
        result[key] = max(low, min(high, value))
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--race", default="protoss", choices=sorted(RACES))
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--opponent", default="IdleBot.dll")
    parser.add_argument("--opponent-race", default="Terran")
    parser.add_argument("--timeout", type=int, default=4)
    args = parser.parse_args()

    race = args.race
    config = RACES[race]
    params = load_params(race)
    save_params(race, params)
    print(f"тренер: {race}, параметры {params}", flush=True)
    history = []

    status_name = {
        "protoss": "status_protoss.txt",
        "zerg": "status_zerg.txt",
        "arena": "status_arena.txt",
        "rush": "status_rush.txt",
    }[race]

    for round_index in range(1, args.rounds + 1):
        print(f"=== круг {round_index}: против {args.opponent} ===", flush=True)
        winner, duration = run_match(race, args.opponent, args.opponent_race, args.timeout)
        workers = read_key(status_name, "workers")
        army = read_key(status_name, "army")
        buildings = read_key(status_name, "buildings")
        print(
            f"   итог: {winner}, {duration} с, рабочих {workers}, армии {army}, зданий {buildings}",
            flush=True,
        )
        try:
            answer = ask_model(race, params, winner, duration, workers, army, buildings, history)
        except Exception as error:  # noqa: BLE001
            print(f"   ошибка модели: {error}", flush=True)
            break
        proposed = parse_json(answer, config["limits"])
        if not proposed:
            print(f"   модель ответила без JSON: {answer[:120]!r}", flush=True)
            history.append({"params": params, "winner": winner})
            continue
        new_params = clamp(race, {**params, **proposed})
        history.append({"params": params, "winner": winner, "next": new_params})
        print(f"   модель предложила: {json.dumps(new_params)}", flush=True)
        params = new_params
        save_params(race, params)

    print("=== итог ===", flush=True)
    for item in history:
        print(json.dumps(item, ensure_ascii=False), flush=True)
    print(f"последние параметры: {json.dumps(params)}", flush=True)


if __name__ == "__main__":
    main()
