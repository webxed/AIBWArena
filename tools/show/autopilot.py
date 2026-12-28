"""Автономный шоу-цикл AIBWArena на Battle.net (PvPGN).

Один раунд:
  1. выбрать карту (4 игрока), пару ботов и слоты;
  2. запустить хост-клиент (аккаунт из конфига), залогиниться, создать игру кнопками Win32;
  3. запустить джойнер (второй аккаунт), залогиниться, Join Game по имени;
  4. подождать WAIT_SECONDS (открытые слоты для новых игроков);
  5. нажать OK/Start в лобби хоста;
  6. дождаться конца матча (result_*.txt) или таймаута;
  7. сохранить результаты и поставить задание локальному тренеру (Strata) в очередь;
  8. на старте следующего матча запустить это задание — Strata учится параллельно игре;
  9. погасить клиентов и повторить.

Лог: show.log, rounds.jsonl, results/<раунд>/, training.log.
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import traceback
import urllib.request
import winreg
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = Path(os.environ.get("ARENA_SHOW_CONFIG") or (SCRIPT_DIR / "show.local.json"))


def load_config(path):
    if not path.exists():
        raise SystemExit(
            f"Нет конфига {path}. Скопируйте tools/show/show.local.example.json в "
            "show.local.json (или задайте ARENA_SHOW_CONFIG) и заполните пути/аккаунты. "
            "Пароли в репозиторий не коммитить."
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SystemExit(f"Не читается конфиг {path}: {error}")
    show = Path(data.get("show_dir", path.parent)).expanduser()
    data["show_dir"] = str(show)
    data.setdefault("host_game", str(show / "host" / "game"))
    data.setdefault("join_game", str(show / "join" / "game"))
    data.setdefault("map_pool", str(show / "maps-pool"))
    data.setdefault("game_name", "AIBWArena")
    data.setdefault("game_type", "Top vs Bottom")
    data.setdefault("game_speed", "Fastest")
    data.setdefault("names_file", str(SCRIPT_DIR / "game_names.txt"))
    data.setdefault("wait_seconds", 30)
    data.setdefault("max_match_seconds", 300)
    data.setdefault("speed_override_ms", 16)
    data.setdefault("strata_url", "http://127.0.0.1:8090/v1/models")
    data.setdefault("pvpgn_restart_cmd", "")
    data.setdefault("tools_dir", str(SCRIPT_DIR.parent))
    if not data.get("gateway"):
        raise SystemExit("В конфиге не задан gateway (хост PvPGN, например 203.0.113.10)")
    for key in ("host_account", "join_account"):
        value = data.get(key)
        if not (isinstance(value, list) and len(value) == 2 and all(isinstance(v, str) and v for v in value)):
            raise SystemExit(f"В конфиге {key} должен быть [логин, пароль]")
    return data


CFG = load_config(CONFIG_PATH)
ROOT = Path(CFG["show_dir"])
HOST_DIR = Path(CFG["host_game"])
JOIN_DIR = Path(CFG["join_game"])
POOL = Path(CFG["map_pool"])
ARCHIVE = ROOT / "results"
JOBS = ROOT / "train_jobs"
LOG = ROOT / "show.log"
ROUNDS = ROOT / "rounds.jsonl"
TRAIN_LOG = ROOT / "training_worker.log"
PY = CFG.get("python") or sys.executable
STRATA_PY = CFG.get("strata_python", "")
STRATA_START = CFG.get("strata_start", "")
STRATA_URL = CFG["strata_url"]
GATEWAY = CFG["gateway"]
GAME_NAME = CFG["game_name"]
GAME_TYPE = CFG["game_type"]
GAME_SPEED = CFG["game_speed"]
NAMES_FILE = Path(CFG["names_file"])
WAIT_SECONDS = int(CFG["wait_seconds"])
MAX_MATCH_SECONDS = int(CFG["max_match_seconds"])
SPEED_OVERRIDE_MS = CFG.get("speed_override_ms")
if SPEED_OVERRIDE_MS is not None:
    SPEED_OVERRIDE_MS = int(SPEED_OVERRIDE_MS)
TOOLS_DIR = Path(CFG["tools_dir"])
PVPGN_RESTART_CMD = CFG.get("pvpgn_restart_cmd") or ""
DETACHED = 0x00000008 | 0x00000200

HOST_ACCOUNT = tuple(CFG["host_account"])
JOIN_ACCOUNT = tuple(CFG["join_account"])
GAMES = ROOT / "games.jsonl"
PENDING_TRAIN = ROOT / "train_pending.json"


def load_game_names():
    try:
        names = [line.strip() for line in NAMES_FILE.read_text(encoding="utf-8").splitlines()
                 if line.strip() and not line.lstrip().startswith("#")]
    except OSError:
        names = []
    return names or [GAME_NAME]


GAME_NAMES = load_game_names()


def host_menu_choice(bnet, pid, arrow_client, target_client):
    """Выбор в выпадающем списке лобби (Open/Closed/Computer).

    В StarCraft 1.16 список открыт только пока зажата кнопка мыши, поэтому
    нажимаем на стрелку, ведём курсор DIRECTLY к пункту и отпускаем.
    Промежуточная точка ВЫШЕ списка (например y=117 в window-local) закрывает
    меню без выбора — именно из-за неё слот 2 раньше оставался Closed или
    становился Computer. Зоны попадания совпадают с видимыми строками списка
    (window-local: Open ~118-128, Closed ~138-148, Computer ~154-160; клиент
    = window-local - (5,32)). Проверено на живом лобби 31.12.2026.
    """
    bnet.focus_game(pid)
    time.sleep(0.25)
    g = bnet.game_window(pid)

    def to_screen(point):
        pt = wt.POINT(point[0], point[1])
        bnet.user32.ClientToScreen(g["hwnd"], ctypes.byref(pt))
        return pt.x, pt.y

    ax, ay = to_screen(arrow_client)
    tx, ty = to_screen(target_client)
    bnet.user32.SetCursorPos(ax, ay)
    time.sleep(0.25)
    bnet.user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.6)
    bnet.user32.SetCursorPos(tx, ty)
    time.sleep(0.45)
    bnet.user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.5)

sys.path.insert(0, str(SCRIPT_DIR))
import bnet  # noqa: E402

if CFG.get("chaoslauncher"):
    bnet.CHAOS = CFG["chaoslauncher"]
bnet.GATEWAY = GATEWAY

# (dll хоста, раса хоста, dll джойнера, раса джойнера)
PAIRS = [
    ("ZergBot.dll", "Zerg", "ProtossBot.dll", "Protoss"),
    ("ArenaBot.dll", "Terran", "RushBot.dll", "Terran"),
    ("ZergBot.dll", "Zerg", "ArenaBot.dll", "Terran"),
    ("ProtossBot.dll", "Protoss", "RushBot.dll", "Terran"),
    ("ZergBotEasy.dll", "Zerg", "ZergBot.dll", "Zerg"),
    ("RushBot.dll", "Terran", "ArenaBot.dll", "Terran"),
]
TRAINABLE = {
    "ZergBot.dll": "zerg",
    "ProtossBot.dll": "protoss",
    "ArenaBot.dll": "arena",
    "RushBot.dll": "rush",
}

MAPS = []
trainer_proc = None
trainer_job = None
pending_training = []


def log(text):
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}"
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def strata_up():
    try:
        with urllib.request.urlopen(STRATA_URL, timeout=4) as r:
            return r.status == 200
    except Exception:
        return False


def ensure_strata():
    if strata_up():
        return True
    if not STRATA_PY or not STRATA_START:
        log("Strata не отвечает; автозапуск не настроен (strata_python/strata_start в конфиге)")
        return False
    log("Strata не отвечает — запускаю start_model.py в фоне")
    try:
        subprocess.Popen([STRATA_PY, STRATA_START], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=DETACHED)
    except Exception as error:  # noqa: BLE001
        log(f"не удалось запустить Strata: {error}")
    return False


def pvpgn_tcp_ok():
    try:
        with socket.create_connection((GATEWAY, 6112), timeout=5):
            return True
    except OSError:
        return False


def ensure_pvpgn():
    if pvpgn_tcp_ok():
        return True
    log("PvPGN не отвечает на 6112 — пробую перезапустить")
    if not PVPGN_RESTART_CMD:
        log("pvpgn_restart_cmd не задан — перезапуск пропущен")
        return False
    try:
        subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=12", f"root@{GATEWAY}",
             PVPGN_RESTART_CMD],
            capture_output=True, timeout=90,
        )
    except Exception as error:  # noqa: BLE001
        log(f"SSH/PvPGN перезапуск: {error}")
    for _ in range(20):
        if pvpgn_tcp_ok():
            return True
        time.sleep(2)
    return False


def clean_results(game_dir):
    d = game_dir / "bwapi-data" / "results"
    d.mkdir(parents=True, exist_ok=True)
    for p in d.iterdir():
        if p.is_file() and not p.name.startswith("bot_params_"):
            try:
                p.unlink()
            except OSError:
                pass


def copy_pool_maps():
    for d in (HOST_DIR / "maps", JOIN_DIR / "maps"):
        d.mkdir(parents=True, exist_ok=True)
        for src in POOL.iterdir():
            if src.is_file():
                dst = d / src.name
                if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                    shutil.copy2(src, dst)


def set_recent_map(map_name):
    host_path = str(HOST_DIR / "maps" / map_name)
    join_path = str(JOIN_DIR / "maps" / map_name)
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                        r"Software\Blizzard Entertainment\Starcraft", 0,
                        winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
        try:
            value, typ = winreg.QueryValueEx(k, "Recent Maps")
        except OSError:
            value, typ = [], winreg.REG_MULTI_SZ
        if typ not in (winreg.REG_MULTI_SZ, winreg.REG_SZ):
            typ = winreg.REG_MULTI_SZ
        if isinstance(value, str):
            value = [value]
        old = [p for p in value if not (
            p.lower().startswith(str(HOST_DIR).lower()) or p.lower().startswith(str(JOIN_DIR).lower())
        )]
        fresh = []
        for p in [host_path, join_path] + old:
            if p not in fresh:
                fresh.append(p)
        winreg.SetValueEx(k, "Recent Maps", 0, winreg.REG_MULTI_SZ, fresh)


def parse_kv(path):
    result = {}
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return result
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            result[key.strip()] = value.strip()
    return result


def result_files(results_dir):
    try:
        return sorted(p for p in Path(results_dir).glob("result_*.txt") if p.is_file())
    except OSError:
        return []


def read_status(results_dir, race_key):
    data = parse_kv(Path(results_dir) / f"status_{race_key}.txt")
    out = {}
    for key in ("frame", "workers", "army", "buildings", "minerals"):
        try:
            out[key] = int(data.get(key, 0))
        except ValueError:
            out[key] = 0
    if "lings" in data:
        try:
            out["lings"] = int(data.get("lings") or 0)
        except ValueError:
            out["lings"] = 0
    return out


STATUS_KEYS = dict(TRAINABLE)
STATUS_KEYS["ZergBotEasy.dll"] = "zerg"


def resource_score(game_dir, bot):
    """Счёт для таймаута: боевые юниты*3 + рабочие + здания*2 + минералы/1000 (≤5).

    Накопленные минералы больше не решают исход: боты могут копить тысячи
    минералов, и старая формула отдавала победу просто более «жадному» боту.
    """
    key = STATUS_KEYS.get(bot)
    if not key:
        return None, {}
    status = read_status(game_dir / "bwapi-data" / "results", key)
    if not status.get("frame"):
        return None, status
    army = status.get("lings", status.get("army", 0))
    score = (army * 3 + status.get("workers", 0)
             + status.get("buildings", 0) * 2
             + min(status.get("minerals", 0) // 1000, 5))
    return score, status


def wait_until(fn, timeout, interval=0.5):
    end = time.time() + timeout
    while time.time() < end:
        value = fn()
        if value:
            return value
        time.sleep(interval)
    return None


def choose_trainer(participants):
    """participants: список dict(role, bot, winner, result, status, results_dir)."""
    global trainer_proc, trainer_job
    if trainer_proc is not None and trainer_proc.poll() is None:
        log("тренер ещё занят предыдущим заданием — пропускаю обучение в этом раунде")
        return False
    trainer_proc = None
    candidates = [p for p in participants if p["bot"] in TRAINABLE]
    if not candidates:
        return False
    losers = [p for p in candidates if p.get("winner") == 0]
    if not losers:
        log("обучаемого проигравшего нет — Qwen обучает победителя")
    target = (losers or candidates)[0]
    race = TRAINABLE[target["bot"]]
    # у ZergBotEasy нет статуса с ключом zerg — сюда не попадёт (не в TRAINABLE)
    st = target["status"]
    job = {
        "round": target["round"],
        "label": target["label"],
        "race": race,
        "results_dir": str(target["results_dir"]),
        "winner": "наш бот" if target.get("winner") == 1 else "противник",
        "duration": int(target.get("duration") or int(st.get("frame", 0) / 24)),
        "workers": st.get("workers", 0),
        "army": st.get("army", 0),
        "buildings": st.get("buildings", 0),
        "history_file": str(ROOT / f"train_history_{target['role']}_{race}.json"),
        "tools_dir": str(TOOLS_DIR),
    }
    JOBS.mkdir(parents=True, exist_ok=True)
    job_path = JOBS / f"job-{datetime.now():%Y%m%d-%H%M%S}-r{target['round']}.json"
    job_path.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    out = open(TRAIN_LOG, "a", encoding="utf-8")
    env = os.environ.copy()
    env["ARENA_SHOW_DIR"] = str(ROOT)
    env["ARENA_TOOLS_DIR"] = str(TOOLS_DIR)
    trainer_proc = subprocess.Popen(
        [PY, str(SCRIPT_DIR / "online_trainer.py"), str(job_path)],
        stdout=out, stderr=subprocess.STDOUT, cwd=str(ROOT), env=env,
    )
    out.close()
    trainer_job = job_path
    log(f"тренер запущен: {target['label']} ({race}), задание {job_path.name}")
    return True


def participants_from_meta(meta, results_dirs):
    """Участники тренера из записи матча (games.jsonl/round.json) и каталогов results."""
    out = []
    duration = int(meta.get("duration_approx_s") or 0)
    for role, bot_key, win_key, label_tpl in (
        ("host", "host_bot", "host_winner", "хост {bot} vs {other}"),
        ("join", "join_bot", "join_winner", "джойнер {bot} vs {other}"),
    ):
        bot = meta.get(bot_key)
        race = TRAINABLE.get(bot)
        if not race or role not in results_dirs:
            continue
        other = meta.get("join_bot" if role == "host" else "host_bot")
        out.append({
            "role": role, "bot": bot, "race": race, "round": meta.get("round", 0),
            "results_dir": str(results_dirs[role]),
            "winner": meta.get(win_key, -1),
            "status": read_status(results_dirs[role], STATUS_KEYS.get(bot, race)),
            "label": label_tpl.format(bot=bot, other=other),
            "duration": duration,
        })
    return out


def save_pending_training(participants):
    try:
        PENDING_TRAIN.write_text(json.dumps(participants, ensure_ascii=False, indent=1),
                                 encoding="utf-8")
    except OSError as error:
        log(f"не удалось сохранить очередь обучения: {error}")


def clear_pending_training():
    try:
        PENDING_TRAIN.unlink()
    except OSError:
        pass


def load_pending_training():
    """Очередь обучения: файл train_pending.json, иначе последний архив раунда."""
    try:
        data = json.loads(PENDING_TRAIN.read_text(encoding="utf-8"))
        if isinstance(data, list) and data:
            return data
    except (OSError, json.JSONDecodeError):
        pass
    try:
        archives = sorted(
            (p for p in ARCHIVE.iterdir() if p.is_dir() and (p / "round.json").exists()),
            key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        archives = []
    for arch in archives[:20]:
        try:
            meta = json.loads((arch / "round.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if int(meta.get("duration_approx_s") or 0) < 20:
            continue
        parts = participants_from_meta(meta, {"host": arch / "host", "join": arch / "join"})
        if parts:
            return parts
    return []


def launch_pending_training():
    """Запускает обучение по прошлому матчу в тот момент, когда идёт текущий."""
    global pending_training
    if not pending_training:
        return
    if trainer_proc is not None and trainer_proc.poll() is None:
        log("тренер ещё занят — задание обучения остаётся в очереди")
        return
    batch = pending_training
    try:
        if int(batch[0].get("duration") or 0) < 20:
            log("прошлый матч короче 20 с — тренировку пропускаю")
        else:
            if choose_trainer(batch):
                log("Strata учится параллельно с текущим матчем")
            else:
                log("Qwen/Strata в этом раунде не запускалась")
    except Exception as error:  # noqa: BLE001
        log(f"не удалось поставить тренировку: {error}")
    pending_training = []
    clear_pending_training()


def one_round(round_no, wait_seconds):
    global trainer_proc, pending_training
    started_at = time.time()
    pair = PAIRS[(round_no - 1) % len(PAIRS)]
    hbot, hrace, jbot, jrace = pair
    map_name = MAPS[(round_no - 1) % len(MAPS)]
    game_name = GAME_NAMES[(round_no - 1) % len(GAME_NAMES)]
    log(f"=== раунд {round_no}: «{game_name}» {map_name}; хост {hbot} ({hrace}) vs джойнер {jbot} ({jrace}) ===")

    ensure_pvpgn()
    ensure_strata()
    bnet = __import__("bnet")
    bnet.kill_all_starcraft()
    time.sleep(2)
    bnet.set_gateway(GATEWAY)
    if SPEED_OVERRIDE_MS is not None:
        bnet.set_speed_override(HOST_DIR, SPEED_OVERRIDE_MS)
        bnet.set_speed_override(JOIN_DIR, SPEED_OVERRIDE_MS)
    set_recent_map(map_name)
    clean_results(HOST_DIR)
    clean_results(JOIN_DIR)

    host = bnet.BattleNetClient("host", HOST_DIR, HOST_ACCOUNT[0], HOST_ACCOUNT[1],
                                hbot, hrace, True)
    join = bnet.BattleNetClient("join", JOIN_DIR, JOIN_ACCOUNT[0], JOIN_ACCOUNT[1],
                                jbot, jrace, False)
    host.configure("", game_name)
    join.configure("", game_name)

    round_begin = time.time()
    for launch_attempt in range(1, 4):
        try:
            host.launch(bnet.Launcher())
            break
        except Exception as launch_error:  # noqa: BLE001
            log(f"запуск хоста не удался (попытка {launch_attempt}): {launch_error!r}")
            bnet.kill_all_starcraft()
            time.sleep(2)
    else:
        raise RuntimeError("host: StarCraft не запустился после 3 попыток")
    bnet.move_game(host.pid, 10, 30, 650, 517)
    bnet.do_login(host.pid, host.account, host.password)
    bnet.wait_chat(host.pid, 45)
    log("хост вошёл в канал")
    bnet.create_game(host.pid, game_name, game_type=GAME_TYPE, game_speed=GAME_SPEED)
    log(f"игра «{game_name}» создана кнопками Create/OK ({GAME_TYPE}, скорость {GAME_SPEED})")
    time.sleep(1.5)

    # Слот 2 (Top) закрываем на время входа второго бота, чтобы он сел
    # в слот 3 (Bottom). После входа (ниже) снова открываем слот 2 людям.
    host_menu_choice(bnet, host.pid, (205, 76), (65, 110))
    log("слот 2 (Top) закрыт; запускаем второго бота")

    for launch_attempt in range(1, 4):
        try:
            join.launch(bnet.Launcher())
            break
        except Exception as launch_error:  # noqa: BLE001
            log(f"запуск джойнера не удался (попытка {launch_attempt}): {launch_error!r}")
            for pid in bnet.starcraft_pids():
                if pid != host.pid:
                    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
            time.sleep(2)
    else:
        raise RuntimeError("join: StarCraft не запустился после 3 попыток")
    bnet.move_game(join.pid, 670, 30, 650, 517)
    bnet.do_login(join.pid, join.account, join.password)
    bnet.wait_chat(join.pid, 45)
    log("джойнер вошёл в канал")
    bnet.click_join(join.pid)
    bnet.submit_join(join.pid, game_name)
    joined = wait_until(
        lambda: bnet.join_dialog(join.pid) is None and bnet.chat_dialog(join.pid) is None, 12)
    if not joined:
        raise RuntimeError("Join не удался (остался диалог Join/ошибка)")
    # Open — центр видимой строки списка: window-local y=122 -> client y=90.
    host_menu_choice(bnet, host.pid, (205, 76), (65, 90))
    log("слот 2 (Top) снова открыт; бот в слоте 3 (Bottom), слоты 2 и 4 открыты")
    log(f"джойнер в лобби; ждём {wait_seconds} с открытые слоты")
    bnet.move_game(host.pid, 10, 30, 650, 517)
    bnet.move_game(join.pid, 670, 30, 650, 517)
    time.sleep(wait_seconds)

    def started():
        h = (bnet.game_window(host.pid) or {}).get("text", "")
        j = (bnet.game_window(join.pid) or {}).get("text", "")
        return h and j and h != "Brood War" and j != "Brood War"

    def click_start():
        bnet.move_game(host.pid, 10, 30, 650, 517)
        bnet.move_game(join.pid, 670, 30, 650, 517)
        time.sleep(0.25)
        bnet.click_client(host.pid, 515, 393)

    started_ok = False
    for attempt in range(1, 4):
        click_start()
        log(f"нажат OK/Start в лобби хоста (попытка {attempt})")
        if wait_until(started, 10, 0.5):
            started_ok = True
            break
        log("матч не начался за 10 с — пробую снова")
    if not started_ok:
        raise RuntimeError("матч не начался после Start")
    log("матч начался")
    match_start = time.time()
    launch_pending_training()

    results = {}
    deadline = time.time() + MAX_MATCH_SECONDS
    timed_out = False
    while time.time() < deadline:
        for role, game_dir in (("host", HOST_DIR), ("join", JOIN_DIR)):
            files = result_files(game_dir / "bwapi-data" / "results")
            if files:
                results[role] = max(files, key=lambda p: p.stat().st_mtime)
        if results:
            break
        # если кто-то из клиентов пропал — раунд сломан
        if not bnet.game_window(host.pid) or not bnet.game_window(join.pid):
            raise RuntimeError("клиент StarCraft исчез во время матча")
        time.sleep(2)
    if not results:
        timed_out = True
        log("таймаут матча — завершаю раунд принудительно")
    else:
        time.sleep(1.5)

    # Разбор результатов
    host_kv = parse_kv(results.get("host", "")) if "host" in results else {}
    join_kv = parse_kv(results.get("join", "")) if "join" in results else {}
    host_winner = int(host_kv.get("winner", -1)) if host_kv else -1
    join_winner = int(join_kv.get("winner", -1)) if join_kv else -1
    duration = int(time.time() - match_start)
    timeout_winner = ""
    host_score = join_score = None
    if timed_out:
        host_score, host_status = resource_score(HOST_DIR, hbot)
        join_score, join_status = resource_score(JOIN_DIR, jbot)
        duration = int(time.time() - match_start)
        if host_score is not None and join_score is not None:
            if host_score > join_score:
                host_winner, join_winner = 1, 0
                timeout_winner = f"хост {hbot} по ресурсам ({host_score}:{join_score})"
            elif join_score > host_score:
                host_winner, join_winner = 0, 1
                timeout_winner = f"джойнер {jbot} по ресурсам ({join_score}:{host_score})"
            else:
                timeout_winner = f"ничья по ресурсам ({host_score}:{join_score})"
            log(f"победитель по ресурсам: {timeout_winner}")
    if not timed_out:
        # result_*.txt мог записать только проигравший (winner=0) — достраиваем пару.
        if host_winner == -1 and join_winner == 0:
            host_winner = 1
        elif join_winner == -1 and host_winner == 0:
            join_winner = 1
        host_score, _ = resource_score(HOST_DIR, hbot)
        join_score, _ = resource_score(JOIN_DIR, jbot)
    log(f"результат: хост winner={host_winner}, джойнер winner={join_winner}, ~{duration} с"
        + (" (таймаут)" if timed_out else ""))

    # Архив улик раунда
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    arch = ARCHIVE / f"{stamp}-r{round_no}-{Path(map_name).stem}-{hbot}-vs-{jbot}"
    arch.mkdir(parents=True, exist_ok=True)
    for role, game_dir in (("host", HOST_DIR), ("join", JOIN_DIR)):
        src = game_dir / "bwapi-data" / "results"
        dst = arch / role
        dst.mkdir(exist_ok=True)
        if src.exists():
            for p in src.iterdir():
                if p.is_file() and not p.name.startswith("bot_params_"):
                    try:
                        shutil.copy2(p, dst / p.name)
                    except OSError:
                        pass
    meta = {
        "round": round_no, "game_name": game_name, "map": map_name,
        "host_bot": hbot, "host_race": hrace, "host_winner": host_winner,
        "join_bot": jbot, "join_race": jrace, "join_winner": join_winner,
        "host_team": "Top",
        "join_team": "Bottom",
        "host_score": host_score, "join_score": join_score,
        "duration_approx_s": duration, "timed_out": timed_out,
        "timeout_winner": timeout_winner,
        "started_at": datetime.fromtimestamp(started_at).isoformat(),
        "spent_s": round(time.time() - started_at, 1),
    }
    for role, bot, game_dir in (("host", hbot, HOST_DIR), ("join", jbot, JOIN_DIR)):
        key = STATUS_KEYS.get(bot)
        st = read_status(game_dir / "bwapi-data" / "results", key) if key else {}
        for field in ("workers", "army", "buildings", "minerals"):
            meta[f"{role}_{field}"] = st.get(field, 0)
    (arch / "round.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(ROUNDS, "a", encoding="utf-8") as f:
        f.write(json.dumps(meta, ensure_ascii=False) + "\n")
    with open(GAMES, "a", encoding="utf-8") as f:
        f.write(json.dumps(meta, ensure_ascii=False) + "\n")
    stats_script = SCRIPT_DIR / "show_stats.py"
    if stats_script.exists():
        subprocess.run([PY, str(stats_script), str(ROOT)], capture_output=True)

    # Онлайн-тренировка одного из ботов (включая исход по ресурсам на таймауте):
    # ставим в очередь, чтобы Strata работала уже во время следующего матча.
    participants = []
    for role, bot, race_key, game_dir, winner, label in (
        ("host", hbot, TRAINABLE.get(hbot), HOST_DIR, host_winner, f"хост {hbot} vs {jbot}"),
        ("join", jbot, TRAINABLE.get(jbot), JOIN_DIR, join_winner, f"джойнер {jbot} vs {hbot}"),
    ):
        if race_key:
            participants.append({
                "role": role, "bot": bot, "race": race_key, "round": round_no,
                "results_dir": str(game_dir / "bwapi-data" / "results"),
                "winner": winner, "status": read_status(game_dir / "bwapi-data" / "results", race_key),
                "label": label, "duration": duration,
            })
    if duration < 20:
        log("матч короче 20 с (обычно пустое лобби) — тренировку пропускаю")
    elif participants:
        pending_training = participants
        save_pending_training(participants)
        log("обучение по этому матчу запустится на старте следующего (параллельно игре)")
    return meta


def main():
    global MAPS, WAIT_SECONDS, MAX_MATCH_SECONDS, pending_training
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-rounds", type=int, default=0, help="0 = бесконечно")
    parser.add_argument("--ignore-stop", action="store_true",
                        help="не проверять STOP_NIGHT (только для ручного теста)")
    parser.add_argument("--wait-seconds", type=int, default=WAIT_SECONDS)
    parser.add_argument("--max-match-seconds", type=int, default=MAX_MATCH_SECONDS)
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args()
    WAIT_SECONDS = args.wait_seconds
    MAX_MATCH_SECONDS = args.max_match_seconds
    sys.path.insert(0, str(SCRIPT_DIR))
    copy_pool_maps()
    MAPS = sorted(p.name for p in POOL.iterdir() if p.is_file() and p.suffix.lower() in (".scm", ".scx"))
    if not MAPS:
        log("нет карт в maps-pool — выход")
        return 1
    ARCHIVE.mkdir(exist_ok=True)
    JOBS.mkdir(exist_ok=True)
    if args.clean:
        # необязательная очистка старых результатов
        pass
    log(f"autopilot старт: карт {len(MAPS)}, пар {len(PAIRS)}, ожидание новичков {WAIT_SECONDS} с")
    ensure_strata()
    pending_training = load_pending_training()
    if pending_training:
        log(f"в очереди обучение по прошлому матчу: {pending_training[0].get('label')}")
    round_no = 0
    failures = 0
    while True:
        if not args.ignore_stop and (ROOT / "STOP_NIGHT").exists():
            log("найден STOP_NIGHT — autopilot останавливается")
            break
        round_no += 1
        try:
            one_round(round_no, WAIT_SECONDS)
            failures = 0
        except KeyboardInterrupt:
            log("остановлено пользователем")
            break
        except Exception as error:  # noqa: BLE001
            failures += 1
            log(f"ошибка раунда {round_no}: {error!r}")
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(traceback.format_exc() + "\n")
            time.sleep(min(20, 3 * failures))
        finally:
            try:
                bnet = __import__("bnet")
                bnet.kill_all_starcraft()
            except Exception:
                pass
            time.sleep(2)
        if args.max_rounds and round_no >= args.max_rounds:
            log(f"достигнут лимит раундов {args.max_rounds}")
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())
