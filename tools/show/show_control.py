"""Кнопка СТОП/СТАРТ для цикла Новогодних игр AIBWArena.

GUI (окно с двумя большими кнопками):
    pythonw tools/show/show_control.py --config L:\\aibwarena-show\\show.local.json

Без GUI:
    python tools/show/show_control.py --stop
    python tools/show/show_control.py --start
    python tools/show/show_control.py --status

СТОП: создаёт <show_dir>/STOP_NIGHT (его уважают ночной наблюдатель, autopilot,
планировщик и публикация медиа), даёт наблюдателю штатно завершить запись,
затем добивает оставшиеся процессы показа (autopilot, StarCraft, ffmpeg-захват,
online_trainer, Strata). HTTP-статистика (порт 8791) остаётся доступной.
СТАРТ: снимает STOP_NIGHT и запускает наблюдателя, который сам поднимает
autopilot, Strata и HTTP.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
CREATE_NO_WINDOW = 0x08000000
DETACHED = 0x00000008 | 0x00000200


def default_config():
    candidates = [
        os.environ.get("ARENA_SHOW_CONFIG"),
        str(SCRIPT_DIR / "show.local.json"),
        r"L:\aibwarena-show\show.local.json",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return Path(candidate)
    return Path(candidates[-1])


def load_show_dir(config_path):
    try:
        cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
        return Path(cfg.get("show_dir") or Path(config_path).parent).resolve()
    except Exception:  # noqa: BLE001
        return Path(config_path).resolve().parent


def log(root, text):
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}"
    print(line, flush=True)
    try:
        with open(root / "show_control.log", "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass


def run_ps(script, timeout=25):
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)
        return r.stdout or ""
    except Exception:  # noqa: BLE001
        return ""


STATE_PS = r"""
$ErrorActionPreference='SilentlyContinue'
Get-CimInstance Win32_Process | Where-Object {
  ($_.Name -eq 'python.exe' -or $_.Name -eq 'pythonw.exe') -and (
     $_.CommandLine -like '*autopilot.py*' -or $_.CommandLine -like '*night_watch.py*' -or
     $_.CommandLine -like '*online_trainer.py*' -or $_.CommandLine -like '*media_publish.py*')
} | ForEach-Object { "py|$($_.ProcessId)|$($_.CommandLine)" }
Get-Process StarCraft -ErrorAction SilentlyContinue | ForEach-Object { "sc|$($_.Id)|" }
Get-CimInstance Win32_Process -Filter "Name='ffmpeg.exe'" | Where-Object { $_.CommandLine -like '*gdigrab*' } | ForEach-Object { "ff|$($_.ProcessId)|" }
Get-Process strata -ErrorAction SilentlyContinue | ForEach-Object { "strata|$($_.Id)|" }
"""


def process_state():
    """Вернуть {'autopilot': [...], 'night_watch': [...], 'trainer': [...], ...}."""
    state = {"autopilot": [], "night_watch": [], "trainer": [], "media_publish": [],
             "starcraft": [], "ffmpeg": [], "strata": []}
    for line in run_ps(STATE_PS).splitlines():
        parts = line.strip().split("|", 2)
        if len(parts) < 2 or not parts[1].isdigit():
            continue
        kind, pid = parts[0], int(parts[1])
        cmd = parts[2] if len(parts) > 2 else ""
        if kind == "py":
            if "autopilot.py" in cmd:
                state["autopilot"].append(pid)
            elif "night_watch.py" in cmd:
                state["night_watch"].append(pid)
            elif "online_trainer.py" in cmd:
                state["trainer"].append(pid)
            elif "media_publish.py" in cmd:
                state["media_publish"].append(pid)
        elif kind == "sc":
            state["starcraft"].append(pid)
        elif kind == "ff":
            state["ffmpeg"].append(pid)
        elif kind == "strata":
            state["strata"].append(pid)
    return state


def describe(state, root):
    flag = (root / "STOP_NIGHT").exists()
    def mark(name, pids):
        return f"{name}: {'работает (PID ' + ', '.join(map(str, pids)) + ')' if pids else 'остановлен'}"
    lines = [
        f"СТОП-флаг: {'УСТАНОВЛЕН' if flag else 'нет'}",
        mark("Autopilot", state["autopilot"]),
        mark("Наблюдатель", state["night_watch"]),
        f"StarCraft: {'окон ' + str(len(state['starcraft'])) if state['starcraft'] else 'нет'}",
        mark("Запись ffmpeg", state["ffmpeg"]),
        mark("Strata (Qwen)", state["strata"]),
    ]
    return "\n".join(lines)


def stop_show(root):
    root.mkdir(parents=True, exist_ok=True)
    flag = root / "STOP_NIGHT"
    flag.write_text(f"СТОП нажат {datetime.now():%Y-%m-%d %H:%M:%S}\n", encoding="utf-8")
    log(root, "СТОП: установлен STOP_NIGHT; даю наблюдателю завершить запись")
    deadline = time.time() + 15
    while time.time() < deadline:
        state = process_state()
        if not state["autopilot"] and not state["night_watch"] and not state["trainer"]:
            break
        time.sleep(1.0)
    kill_ps = r"""
$ErrorActionPreference='SilentlyContinue'
Get-CimInstance Win32_Process | Where-Object {
  ($_.Name -eq 'python.exe' -or $_.Name -eq 'pythonw.exe') -and (
     $_.CommandLine -like '*autopilot.py*' -or $_.CommandLine -like '*night_watch.py*' -or
     $_.CommandLine -like '*online_trainer.py*')
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Get-Process StarCraft | Stop-Process -Force
Get-Process | Where-Object { $_.ProcessName -like 'Chaoslauncher*' } | Stop-Process -Force
Get-CimInstance Win32_Process -Filter "Name='ffmpeg.exe'" | Where-Object { $_.CommandLine -like '*gdigrab*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Get-Process strata | Stop-Process -Force
"""
    run_ps(kill_ps, timeout=30)
    time.sleep(1.5)
    state = process_state()
    alive = {k: v for k, v in state.items() if v and k not in ("media_publish",)}
    log(root, "СТОП: процессы показа остановлены; осталось: "
        + (", ".join(f"{k}={len(v)}" for k, v in alive.items()) if alive else "ничего"))
    return state


def console_python():
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        candidate = exe.with_name("python.exe")
        if candidate.exists():
            return str(candidate)
    return str(exe)


def start_show(root, config_path):
    flag = root / "STOP_NIGHT"
    if flag.exists():
        flag.unlink()
        log(root, "СТАРТ: STOP_NIGHT снят")
    # старый статический http.server на 8791 заменяется живым web_server.py
    run_ps(
        "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' "
        "-and $_.CommandLine -like '*http.server*8791*' } | ForEach-Object "
        "{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
    state = process_state()
    if state["night_watch"]:
        log(root, "СТАРТ: наблюдатель уже работает")
        return state
    python = console_python()
    env = os.environ.copy()
    env["ARENA_SHOW_CONFIG"] = str(config_path)
    env["PYTHONIOENCODING"] = "utf-8"
    out = open(root / "night_watch.out", "a", encoding="utf-8")
    err = open(root / "night_watch.err", "a", encoding="utf-8")
    try:
        subprocess.Popen(
            [python, str(SCRIPT_DIR / "night_watch.py"), "--config", str(config_path)],
            cwd=str(REPO_ROOT), env=env, stdout=out, stderr=err,
            creationflags=DETACHED)
    except Exception as error:  # noqa: BLE001
        log(root, f"СТАРТ: не удалось запустить наблюдателя: {error!r}")
        return process_state()
    time.sleep(1.5)
    log(root, "СТАРТ: наблюдатель запущен (он сам поднимет autopilot, Strata и HTTP)")
    return process_state()


def run_gui(config_path):
    import threading
    import tkinter as tk
    from tkinter import messagebox

    root_dir = load_show_dir(config_path)
    window = tk.Tk()
    window.title("AIBWArena — СТОП/СТАРТ Новогодних игр")
    window.geometry("420x340+80+80")
    window.resizable(False, False)
    window.attributes("-topmost", True)

    status_var = tk.StringVar(value="проверяю состояние…")
    status = tk.Label(window, textvariable=status_var, justify="left", anchor="w",
                      font=("Segoe UI", 9), bg="#111", fg="#ddd", padx=10, pady=8)
    status.pack(fill="x", padx=10, pady=(10, 6))

    buttons = {}
    shared = {"state": None, "done": False, "msg": None}

    def poll():
        if shared["state"] is not None:
            status_var.set(describe(shared["state"], root_dir))
            shared["state"] = None
            if shared["done"]:
                shared["done"] = False
                for button in buttons.values():
                    button.config(state="normal")
                if shared["msg"]:
                    message = shared["msg"]
                    shared["msg"] = None
                    messagebox.showinfo("AIBWArena", message)
        window.after(150, poll)

    def refresh():
        threading.Thread(
            target=lambda: shared.__setitem__("state", process_state()),
            daemon=True).start()

    def action(name):
        for button in buttons.values():
            button.config(state="disabled")

        def work():
            try:
                if name == "stop":
                    state = stop_show(root_dir)
                    shared["msg"] = ("Показ остановлен. Компьютер свободен.\n"
                                     "Для возобновления нажмите «СТАРТ».")
                else:
                    state = start_show(root_dir, config_path)
                shared["done"] = True
                shared["state"] = state
            except Exception as error:  # noqa: BLE001
                shared["msg"] = f"Ошибка: {error!r}"
                shared["done"] = True
                shared["state"] = process_state()

        threading.Thread(target=work, daemon=True).start()

    buttons["stop"] = tk.Button(window, text="■  СТОП — остановить показ", bg="#c62828",
                                fg="white", activebackground="#8e0000", activeforeground="white",
                                font=("Segoe UI", 15, "bold"), height=2, relief="raised",
                                command=lambda: action("stop"))
    buttons["stop"].pack(fill="x", padx=10, pady=(0, 6))
    buttons["start"] = tk.Button(window, text="▶  СТАРТ — запустить показ", bg="#2e7d32",
                                 fg="white", activebackground="#1b5e20", activeforeground="white",
                                 font=("Segoe UI", 15, "bold"), height=2, relief="raised",
                                 command=lambda: action("start"))
    buttons["start"].pack(fill="x", padx=10, pady=(0, 6))
    bottom = tk.Frame(window)
    bottom.pack(fill="x", padx=10, pady=(0, 8))
    tk.Button(bottom, text="Обновить", command=refresh).pack(side="left")
    tk.Button(bottom, text="Закрыть", command=window.destroy).pack(side="right")
    tk.Label(window, text="СТОП снимает флаг и гасит цикл; авто-запуск не поднимет его, пока флаг стоит.",
             font=("Segoe UI", 8), fg="#777", wraplength=400).pack(side="bottom", pady=4)
    refresh()
    window.after(150, poll)
    window.mainloop()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--start", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    config_path = Path(args.config).resolve() if args.config else default_config()
    show_dir = load_show_dir(config_path)
    if args.stop or args.start or args.status:
        if args.stop:
            state = stop_show(show_dir)
        elif args.start:
            state = start_show(show_dir, config_path)
        else:
            state = process_state()
        print(describe(state, show_dir))
        return 0
    run_gui(config_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
