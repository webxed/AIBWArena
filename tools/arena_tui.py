#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AIBWArena TUI — быстрые действия с репозиторием, игрой и характерами ботов.

Запуск:  python tools/arena_tui.py   (или arena-tui.bat, пункт 9 меню start.bat)

Пункты: статус, установка (tools/install.ps1), обновление из GitHub,
шлюз Battle.net из servers.json (raw GitHub), характеры ботов (bot_characters.json).

Без сторонних библиотек (Windows: msvcrt + ANSI). Для скриптов есть CLI:
  python tools/arena_tui.py --status
  python tools/arena_tui.py --list-characters
  python tools/arena_tui.py --apply zerg aggressive
  python tools/arena_tui.py --apply-all balanced
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
REPO = "webxed/AIBWArena"
RAW = "https://raw.githubusercontent.com/" + REPO + "/main/"
API = "https://api.github.com/repos/" + REPO


# ---------------------------------------------------------------------------
# Состояние: игра, файлы, характеры
# ---------------------------------------------------------------------------

def read_game_dir_value():
    f = ROOT / "game_dir.txt"
    if not f.exists():
        return None
    try:
        s = f.read_text(encoding="utf-8", errors="ignore").strip().splitlines()[0].strip()
    except Exception:
        return None
    if not s:
        return None
    p = Path(s)
    if not p.is_absolute():
        p = ROOT / p
    return p


def find_game_dir():
    cands = [read_game_dir_value()]
    if os.environ.get("SC_GAME_DIR"):
        cands.append(Path(os.environ["SC_GAME_DIR"]))
    cands.append(ROOT / "game")
    cands.append(Path(r"C:\Program Files (x86)\Starcraft"))
    for p in cands:
        if p and (p / "StarCraft.exe").exists():
            return p
    return None


def results_dir(game=None):
    g = game or find_game_dir()
    if not g:
        return None
    return g / "bwapi-data" / "results"


def load_chars():
    return json.loads((ROOT / "bot_characters.json").read_text(encoding="utf-8"))["bots"]


def load_custom_chars():
    """Личные характеры из bot_characters_custom.json (локальный файл, не в repo)."""
    f = ROOT / "bot_characters_custom.json"
    if not f.exists():
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        return data.get("bots", {}) if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_custom_chars(custom):
    f = ROOT / "bot_characters_custom.json"
    f.write_text(json.dumps({"version": 1, "bots": custom}, ensure_ascii=False, indent=2) + "\n",
                 encoding="utf-8")


def character_sets(bot, cfg):
    """Встроенные + личные характеры бота: id -> {title, values}."""
    sets = {}
    for cid, ch in cfg["characters"].items():
        sets[cid] = {"title": ch["title"], "values": dict(ch["values"])}
    for name, vals in load_custom_chars().get(bot, {}).items():
        merged = base_values(cfg)
        merged.update({k: int(vals[k]) for k in cfg["params"] if k in vals})
        sets["user:" + name] = {"title": name + " (мой)", "values": merged}
    return sets


def base_values(cfg):
    """Значения «Сбалансированного» = дефолты прошивки бота."""
    chars = cfg["characters"]
    first = next(iter(chars))
    return dict(chars[first]["values"])


def read_bot_values(bot, cfg):
    vals = base_values(cfg)
    rd = results_dir()
    if rd:
        f = rd / cfg["file"]
        if f.exists():
            for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                if "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                if k in cfg["params"]:
                    try:
                        vals[k] = int(v.strip())
                    except ValueError:
                        pass
    return vals


def write_bot_values(bot, cfg, values):
    rd = results_dir()
    if rd is None:
        raise RuntimeError("Игра не найдена — некуда писать bot_params (wbapi-data/results).")
    rd.mkdir(parents=True, exist_ok=True)
    keys = list(cfg["params"].keys())
    lines = ["{}={}".format(k, int(values.get(k, base_values(cfg)[k]))) for k in keys]
    (rd / cfg["file"]).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rd / cfg["file"]


def detect_character(cfg, values, sets=None):
    if sets is None:
        sets = cfg["characters"]
    for cid, ch in sets.items():
        if all(int(ch["values"].get(k, -1)) == int(values.get(k, -2)) for k in cfg["params"]):
            return cid
    return None


def apply_character(bot, cid):
    bots = load_chars()
    cfg = bots[bot]
    ch = cfg["characters"][cid]
    path = write_bot_values(bot, cfg, ch["values"])
    return "{}: характер «{}» → {}".format(cfg["title"], ch["title"], path)


def apply_all(cid):
    bots = load_chars()
    out = []
    for key, cfg in bots.items():
        if cid in cfg["characters"]:
            out.append("{}: «{}»".format(cfg["title"], cfg["characters"][cid]["title"]))
            write_bot_values(key, cfg, cfg["characters"][cid]["values"])
    return out


def status_items():
    """[(ok, что, подробности), ...] для экрана статуса."""
    g = find_game_dir()
    out = []

    def add(ok, name, detail=""):
        out.append(("OK " if ok else "-- ", name, detail))

    add(bool(g), "Игра StarCraft 1.16.1", str(g) if g else "не найдена (game_dir.txt / game\\)")
    for exe in ("arena.exe", "arena-win.exe", "ai-client.exe"):
        add((ROOT / exe).exists(), exe, str(ROOT / exe) if (ROOT / exe).exists() else "нет")
    ai = (ROOT / "bots")
    n = len(list(ai.glob("*.dll"))) if ai.exists() else 0
    add(n >= 8, "Боты (bots\\*.dll)", "{} DLL".format(n) if n else "нет")
    bw = ROOT / "tools" / "bwheadless" / "bwheadless.exe"
    add(bw.exists(), "bwheadless (патченный)", str(bw) if bw.exists() else "нет")
    ff = ROOT / "tools" / "ffmpeg" / "ffmpeg.exe"
    add(ff.exists(), "ffmpeg", str(ff) if ff.exists() else "нет")
    chaos = ROOT / "tools" / "Chaoslauncher" / "Chaoslauncher - MultiInstance.exe"
    add(chaos.exists(), "Chaoslauncher", str(chaos) if chaos.exists() else "нет")
    add((ROOT / "install.bat").exists() or (ROOT / "tools" / "install.ps1").exists(),
        "Установщик", "tools\\install.ps1" if (ROOT / "tools" / "install.ps1").exists() else "нет")
    try:
        srv = json.loads((ROOT / "servers.json").read_text(encoding="utf-8"))
        add(bool(srv.get("gateway")), "Шлюз Battle.net (servers.json)",
            srv.get("gateway") or "gateway пуст — впишите host:port в servers.json")
    except Exception as e:
        add(False, "servers.json", str(e))
    rd = results_dir(g)
    if rd and rd.exists():
        nparams = len(list(rd.glob("bot_params_*.txt")))
        add(True, "Характеры ботов", "{} файлов bot_params; {}/5 профилей".format(nparams, nparams))
    else:
        add(False, "Результаты игры (bwapi-data\\results)", "нет")
    return out


# ---------------------------------------------------------------------------
# Терминал: ANSI-экран, клавиши, меню
# ---------------------------------------------------------------------------

def _enable_ansi():
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if k.GetConsoleMode(h, ctypes.byref(mode)):
                k.SetConsoleMode(h, mode.value | 4)
            try:
                k.SetConsoleTitleW("AIBWArena TUI")
            except Exception:
                pass
        except Exception:
            pass


def _w(s=""):
    try:
        sys.stdout.write(str(s) + "\n")
    except UnicodeEncodeError:
        sys.stdout.write(str(s).encode("ascii", "replace").decode("ascii") + "\n")
    sys.stdout.flush()


def _clear():
    sys.stdout.write("\x1b[2J\x1b[H")
    sys.stdout.flush()


def _c(text, code):
    return "\x1b[%sm%s\x1b[0m" % (code, text)


def _get_key():
    if os.name == "nt":
        import msvcrt
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            c2 = msvcrt.getwch()
            return {"H": "up", "P": "down", "K": "left", "M": "right"}.get(c2, "")
        if ch == "\r":
            return "enter"
        if ch == "\x1b":
            return "esc"
        if ch in ("\x08", "\x7f"):
            return "back"
        return ch.lower()
    s = sys.stdin.readline().strip().lower()
    return {"w": "up", "s": "down", "a": "left", "d": "right", "": "esc"}.get(s, s[:1])


def _pause():
    _w()
    _w(_c("  Нажмите любую клавишу...", "90"))
    _get_key()


def _confirm(question):
    _w()
    _w(_c("  " + question + " [y/N]", "33"))
    while True:
        k = _get_key()
        if k in ("y", "д"):
            return True
        if k in ("n", "н", "enter", "esc"):
            return False


def _menu(title, items, subtitle="", start=0):
    """items: строки. Возвращает индекс или None (Esc/q)."""
    idx = start % len(items)
    while True:
        _clear()
        _w(_c(title, "1;36"))
        if subtitle:
            _w(_c(subtitle, "90"))
        _w()
        for i, label in enumerate(items):
            if i == idx:
                _w("  " + _c("> " + label, "1;97"))
            else:
                _w("    " + label)
        _w()
        _w(_c("  ↑↓ — выбор · Enter — войти · Esc/q — назад", "90"))
        k = _get_key()
        if k in ("up", "w"):
            idx = (idx - 1) % len(items)
        elif k in ("down", "s"):
            idx = (idx + 1) % len(items)
        elif k == "enter":
            return idx
        elif k in ("esc", "q"):
            return None
        elif k.isdigit():
            n = int(k) - 1
            if 0 <= n < len(items):
                return n


def _child_env():
    """Окружение как в start.bat: SC_GAME_DIR, SC_BWHEADLESS, SC_LAUNCHER, PATH."""
    env = os.environ.copy()
    g = find_game_dir()
    if g:
        env["SC_GAME_DIR"] = str(g)
    bw = ROOT / "tools" / "bwheadless" / "bwheadless.exe"
    if bw.exists():
        env["SC_BWHEADLESS"] = str(bw)
    ch = ROOT / "tools" / "Chaoslauncher" / "Chaoslauncher - MultiInstance.exe"
    if ch.exists():
        env["SC_LAUNCHER"] = str(ch)
    ff = ROOT / "tools" / "ffmpeg"
    if ff.exists():
        env["PATH"] = str(ff) + os.pathsep + env.get("PATH", "")
    return env


def _run(args, env=None):
    """Запустить процесс в текущем терминале; вернуть код."""
    _w()
    _w(_c("$ " + " ".join(str(a) for a in args), "90"))
    try:
        return subprocess.call([str(a) for a in args], cwd=str(ROOT), env=env)
    except OSError as e:
        _w("не удалось запустить: {}".format(e))
        return None


# ---------------------------------------------------------------------------
# Действия
# ---------------------------------------------------------------------------

def action_status():
    _clear()
    _w(_c("СТАТУС AIBWArena", "1;36"))
    _w()
    for mark, name, detail in status_items():
        _w("{}  {:<32} {}".format(_c(mark, "32" if mark == "OK " else "33"), name, detail))
    _pause()


def action_install():
    script = ROOT / "tools" / "install.ps1"
    if not script.exists():
        _w("нет tools/install.ps1 — установщик только в поставке/репозитории"); _pause(); return
    args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
            "-Dir", str(ROOT), "-NoLaunch"]
    g = find_game_dir()
    if g:
        args += ["-GameDir", str(g)]
    rc = _run(args)
    _w(); _w("установка: код {}".format(rc))
    _pause()


def _github_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "AIBWArena-TUI",
                                              "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def action_update():
    _clear()
    _w(_c("ОБНОВЛЕНИЕ AIBWArena", "1;36")); _w()
    if (ROOT / ".git").exists():
        _w("есть .git — git pull --ff-only:")
        rc = _run(["git", "-C", str(ROOT), "pull", "--ff-only"])
        _w(); _w("git pull: код {}".format(rc)); _pause(); return
    try:
        rel = _github_json(API + "/releases/latest")
        asset = next((a for a in rel.get("assets", []) if a["name"].lower().endswith(".zip")), None)
        if not asset:
            raise RuntimeError("в последнем релизе нет zip-ассета")
        _w("последний релиз: {} ({})".format(rel.get("tag_name"), asset["name"]))
        cache = ROOT / "cache"; cache.mkdir(exist_ok=True)
        dst = cache / asset["name"]
        req = urllib.request.Request(asset["browser_download_url"],
                                     headers={"User-Agent": "AIBWArena-TUI"})
        with urllib.request.urlopen(req, timeout=120) as r, open(dst, "wb") as f:
            shutil.copyfileobj(r, f)
        with zipfile.ZipFile(dst) as z:
            z.extractall(ROOT)
        _w("распаковано в {}".format(ROOT)); _w("перезапустите TUI, чтобы увидеть новую версию.")
    except Exception as e:
        _w("release не скачан: {}".format(e))
        _w("если репозиторий ещё не опубликован — это ожидаемо.")
    _pause()


def action_bnet():
    script = ROOT / "tools" / "set-bnet-gateway.ps1"
    if not script.exists():
        _w("нет tools/set-bnet-gateway.ps1"); _pause(); return
    rc = _run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)])
    _w(); _w("шлюз Battle.net: код {}".format(rc))
    _pause()


def action_enter_bnet():
    try:
        srv = json.loads((ROOT / "servers.json").read_text(encoding="utf-8"))
    except Exception as e:
        _w("servers.json: {}".format(e)); _pause(); return
    opts = []
    if srv.get("gateway"):
        opts.append(("публичный", srv["gateway"]))
    if srv.get("gateway_lan"):
        opts.append(("локальный (LAN)", srv["gateway_lan"]))
    if not opts:
        _w("gateway пуст в servers.json — впишите host[:port]"); _pause(); return
    if len(opts) > 1:
        idx = _menu("Войти в Battle.net — какой адрес?",
                    ["{} — {}".format(n, g) for n, g in opts])
        if idx is None:
            return
        gw = opts[idx][1]
    else:
        gw = opts[0][1]
    host = gw.split(":")[0]
    exe = ROOT / "arena.exe"
    if not exe.exists():
        _w("нет arena.exe — сначала установите"); _pause(); return
    rc = _run([str(exe), "bnet", "--host", host], env=_child_env())
    _w(); _w("вход в Battle.net: код {}".format(rc)); _pause()

def action_start():
    bat = ROOT / "start.bat"
    if bat.exists():
        _run(["cmd", "/c", str(bat)])
    else:
        _w("нет start.bat в {}".format(ROOT)); _pause()


def action_ai_help():
    _clear()
    _w(_c("ИИ И СВОЙ БОТ", "1;36")); _w()
    _w("Характеры — быстрый старт. Если у вас есть ИИ, бота можно прокачать:")
    _w()
    _w("  локальный LLM-тренер параметров:")
    _w("      python tools\\train_bot.py --race zerg --rounds 3")
    _w("      (нужен OpenAI-совместимый сервер, ARENA_LLM_BASE)")
    _w("  LLM играет через TCP-мост:")
    _w("      python tools\\llm_client.py   +   arena.exe ai --ai-a IdleBot.dll --timeout 8")
    _w("  свой бот DLL: arena.exe match --ai-b MyBot.dll --timeout 10")
    _w("  свой ИИ на любом языке: docs\\PROTOCOL-BRIDGE.md")
    _w()
    _w("TUI не трогает bot_params, пока вы сами не выберете характер;")
    _w("ИИ-тренер пишет те же bot_params_*.txt — TUI покажет такие значения как «свои».")
    _w("Текущие значения можно сохранить как «мой характер» (локально, не в git).")
    _pause()

# ---------------------------------------------------------------------------
# Характеры ботов
# ---------------------------------------------------------------------------

def _char_title(cfg, cid):
    return cfg["characters"][cid]["title"] if cid else "свои значения"


def _edit_bot(bot, cfg):
    vals = read_bot_values(bot, cfg)
    keys = list(cfg["params"].keys())
    i = 0
    while True:
        _clear()
        _w(_c("{} — свои значения".format(cfg["title"]), "1;36"))
        _w(_c("  ←→ меняют значение; Enter — сохранить; Esc — отмена", "90"))
        _w()
        for j, k in enumerate(keys):
            meta = cfg["params"][k]
            cur = "> " if j == i else "  "
            label = meta.get("label", k)
            _w("{} {:<24} {:>6}   ({}..{}, шаг {})".format(
                _c(cur, "1;97"), label, vals[k], meta["min"], meta["max"], meta.get("step", 1)))
        _w()
        _w("  {}".format(k if i >= len(keys) else keys[i]))
        k = _get_key()
        if k == "up":
            i = (i - 1) % len(keys)
        elif k == "down":
            i = (i + 1) % len(keys)
        elif k in ("left", "right"):
            key = keys[i]; meta = cfg["params"][key]
            step = int(meta.get("step", 1))
            v = vals[key] + (step if k == "right" else -step)
            vals[key] = max(int(meta["min"]), min(int(meta["max"]), v))
        elif k == "enter":
            path = write_bot_values(bot, cfg, vals)
            _w(); _w("сохранено: {}".format(path)); _pause(); return True
        elif k in ("esc", "q"):
            return False


def _save_custom(bot, cfg, vals):
    _clear()
    _w("Сохранить текущие значения как «мой характер»")
    _w("Имя характера (Enter — отмена):")
    try:
        name = input("  > ").strip()
    except EOFError:
        return
    if not name:
        return
    custom = load_custom_chars()
    custom.setdefault(bot, {})[name] = {k: int(vals[k]) for k in cfg["params"]}
    save_custom_chars(custom)
    _clear()
    _w("Сохранён характер «{}» для {} → bot_characters_custom.json".format(name, cfg["title"]))
    _pause()


def _bot_screen(bot, cfg):
    while True:
        cur = read_bot_values(bot, cfg)
        sets = character_sets(bot, cfg)
        ids = list(sets)
        cid = detect_character(cfg, cur, sets)
        labels = []
        for c in ids:
            ch = sets[c]
            mark = " *" if c == cid else ""
            labels.append("{} — {}{}".format(ch["title"], " ".join(str(ch["values"][k]) for k in cfg["params"]), mark))
        labels.append("Свои значения (ползунки)")
        labels.append("Сохранить текущие как «мой характер»…")
        labels.append("Назад")
        title_now = sets[cid]["title"] if cid else "свои значения"
        idx = _menu("{} — характер".format(cfg["title"]), labels,
                    subtitle="сейчас: {}   (Enter — применить)".format(title_now))
        if idx is None or idx == len(labels) - 1:
            return
        try:
            if idx < len(ids):
                if cid is None and not _confirm("Текущие значения не из пресетов (возможно, их настроил ИИ). Перезаписать?"):
                    continue
                path = write_bot_values(bot, cfg, sets[ids[idx]]["values"])
                _clear()
                _w("{}: характер «{}» → {}".format(cfg["title"], sets[ids[idx]]["title"], path))
                _pause()
            elif idx == len(ids):
                _edit_bot(bot, cfg)
            elif idx == len(ids) + 1:
                _save_custom(bot, cfg, cur)
        except Exception as e:
            _w(str(e)); _pause()

def _chars_all(bots):
    names = list(next(iter(bots.values()))["characters"].keys())
    labels = [bots[next(iter(bots))]["characters"][c]["title"] for c in names] + ["Назад"]
    idx = _menu("Характер для ВСЕХ ботов", labels, subtitle="применится к zerg, zerg_easy, protoss, arena, rush")
    if idx is None or idx == len(labels) - 1:
        return
    try:
        out = apply_all(names[idx])
        _clear(); _w("Применено:"); [ _w("  " + x) for x in out ]; _pause()
    except Exception as e:
        _w(str(e)); _pause()


def characters_screen():
    try:
        bots = load_chars()
    except Exception as e:
        _w("не прочитан bot_characters.json: {}".format(e)); _pause(); return
    if results_dir() is None:
        _w("Игра не найдена: характерам некуда писать bot_params_*.txt."); _pause(); return
    while True:
        labels = []
        for key, cfg in bots.items():
            cur = read_bot_values(key, cfg)
            sets = character_sets(key, cfg)
            cid = detect_character(cfg, cur, sets)
            title_now = sets[cid]["title"] if cid else "свои значения"
            labels.append("{:<14} {}".format(cfg["title"], title_now))
        labels.append("Характер для ВСЕХ ботов…")
        labels.append("Назад")
        idx = _menu("ХАРАКТЕРЫ БОТОВ", labels,
                    subtitle="Enter — настроить бота; значения пишутся в bwapi-data/results/bot_params_*.txt")
        if idx is None or idx == len(labels) - 1:
            return
        if idx == len(labels) - 2:
            _chars_all(bots)
            continue
        _bot_screen(list(bots)[idx], bots[list(bots)[idx]])


# ---------------------------------------------------------------------------
# Главное меню и CLI
# ---------------------------------------------------------------------------

def run_ui():
    _enable_ansi()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    labels = [
        "Статус и диагностика",
        "Установить / доустановить (install.ps1)",
        "Обновить AIBWArena из GitHub",
        "Battle.net: обновить шлюз из servers.json",
        "Войти в Battle.net (наш сервер)",
        "Характеры ботов",
        "ИИ и свой бот — шпаргалка",
        "Запустить игру (start.bat)",
        "Выход",
    ]
    while True:
        idx = _menu("AIBWArena — TUI", labels,
                    subtitle="{}   версия 0.1".format(ROOT))
        if idx is None or idx == len(labels) - 1:
            break
        try:
            if idx == 0: action_status()
            elif idx == 1: action_install()
            elif idx == 2: action_update()
            elif idx == 3: action_bnet()
            elif idx == 4: action_enter_bnet()
            elif idx == 5: characters_screen()
            elif idx == 6: action_ai_help()
            elif idx == 7: action_start()
        except KeyboardInterrupt:
            pass
    _clear()
    _w("До встречи!")


def cli(argv):
    ap = argparse.ArgumentParser(description="AIBWArena TUI / CLI")
    ap.add_argument("--status", action="store_true", help="показать статус")
    ap.add_argument("--list-characters", action="store_true", help="список ботов и характеров")
    ap.add_argument("--apply", nargs=2, metavar=("BOT", "CHARACTER"), help="применить характер одному боту")
    ap.add_argument("--apply-all", metavar="CHARACTER", help="применить характер всем ботам")
    a = ap.parse_args(argv)
    if a.status:
        for mark, name, detail in status_items():
            print(mark, name, "--", detail)
        return 0
    if a.list_characters:
        bots = load_chars()
        for key, cfg in bots.items():
            print("{} ({}) — {}: {}".format(key, cfg["title"], cfg["file"], ", ".join(cfg["characters"])))
        return 0
    if a.apply:
        bot, cid = a.apply
        bots = load_chars()
        if bot not in bots or cid not in bots[bot]["characters"]:
            print("нет такого бота/характера"); return 2
        print(apply_character(bot, cid)); return 0
    if a.apply_all:
        bots = load_chars()
        if a.apply_all not in next(iter(bots.values()))["characters"]:
            print("нет такого характера"); return 2
        for line in apply_all(a.apply_all):
            print(line)
        return 0
    if len(argv) == 0:
        run_ui(); return 0
    return 0


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
