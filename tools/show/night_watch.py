"""Ночной наблюдатель AIBWArena Show.

  python tools/show/night_watch.py --config L:\\aibwarena-show\\show.local.json

Что делает:
  * стережёт autopilot (перезапускает при падении/зависании), HTTP-статистику
    (порт 8791) и Strata;
  * пишет видео каждого матча в stats/media/video (оба окна ботов рядом,
    hstack 1280x480, 12 fps) через gdigrab title=... — не зависит от того,
    какое окно на переднем плане;
  * делает скриншоты лобби и матча (каждые 20 с + финальный) в
    stats/media/screenshots;
  * держит экран/систему активными (SetThreadExecutionState).

Остановить: удалить файл STOP_NIGHT в каталоге show_dir (или убить процесс).
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
CREATE_NO_WINDOW = 0x08000000
DETACHED = 0x00000008 | 0x00000200
ROUND_RE = re.compile(
    r"=== раунд (\d+): «(.+?)» (.+?); хост (\S+) \((\S+)\) vs джойнер (\S+) \((\S+)\) ===")
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002


def stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def safe_name(text):
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", str(text or "game")).strip("_")
    return (cleaned or "game")[:40]


def enum_game_windows():
    result = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def callback(hwnd, _):
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value != "SWarClass":
            return True
        if not user32.IsWindowVisible(hwnd):
            return True
        title = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, title, 256)
        rect = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        result.append({
            "hwnd": int(hwnd), "title": title.value,
            "x": rect.left, "y": rect.top,
            "w": rect.right - rect.left, "h": rect.bottom - rect.top,
        })
        return True

    user32.EnumWindows(proc(callback), 0)
    return sorted(result, key=lambda w: (w["x"], w["y"]))


def bot_titles():
    wins = [w for w in enum_game_windows()
            if w["title"] and w["title"] != "Brood War" and "Bot" in w["title"]]
    seen, titles = set(), []
    for w in wins:
        if w["title"] not in seen:
            seen.add(w["title"])
            titles.append(w["title"])
    return titles[:2]


def set_game_topmost(topmost):
    windows = enum_game_windows()
    if not windows:
        return
    flag = -1 if topmost else -2
    for w in windows:
        if user32.IsIconic(w["hwnd"]):
            user32.ShowWindow(w["hwnd"], 9)
        user32.SetWindowPos(w["hwnd"], wt.HWND(flag), 0, 0, 0, 0,
                            0x0001 | 0x0002 | 0x0010)  # NOSIZE|NOMOVE|NOACTIVATE


class NightWatch:
    def __init__(self, config_path):
        self.config_path = Path(config_path).resolve()
        self.cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.root = Path(self.cfg.get("show_dir", self.config_path.parent)).resolve()
        self.log_path = self.root / "show.log"
        self.stats_dir = self.root / "stats"
        self.video_dir = self.stats_dir / "media" / "video"
        self.shot_dir = self.stats_dir / "media" / "screenshots"
        self.log_file = self.root / "night_watch.log"
        self.stop_file = self.root / "STOP_NIGHT"
        for d in (self.video_dir, self.shot_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.python = self.cfg.get("python") or sys.executable
        self.ffmpeg = self.cfg.get("ffmpeg") or shutil.which("ffmpeg")
        self.autopilot = SCRIPT_DIR / "autopilot.py"
        self.tools_dir = Path(self.cfg.get("tools_dir") or SCRIPT_DIR.parent)
        self.repo_root = self.tools_dir.parent
        self.http_port = int(self.cfg.get("http_port") or 8791)
        self.web_server = SCRIPT_DIR / "web_server.py"
        self.vps_tunnel = SCRIPT_DIR / "vps_tunnel.py"
        self.tunnel_enabled = bool(self.cfg.get("vps_tunnel", True))
        self.vps_host = str(self.cfg.get("vps_host") or "185.255.132.239")
        self.vps_remote_port = int(self.cfg.get("vps_remote_port") or 18791)
        self.last_tunnel_check = 0.0
        self.disk_budget_gb = float(self.cfg.get("media_budget_gb") or 6.0)
        self.disk_low_gb = float(self.cfg.get("disk_low_gb") or 3.0)
        self.last_disk_check = 0.0
        self.last_disk_log = 0.0
        self.disk_pruned_total = 0
        self.strata_url = self.cfg.get("strata_url", "http://127.0.0.1:8090/v1/models")
        self.lines_seen = 0
        self.round_no = 0
        self.game_name = "game"
        self.host_bot = ""
        self.join_bot = ""
        self.match = None
        self.lobby_due = None
        self.lobby_round = 0
        self.lobby_name = "game"
        self.last_ps_check = 0.0
        self.last_http_check = 0.0
        self.last_strata_check = 0.0
        self.last_power_touch = 0.0
        self.strata_started_at = 0.0
        self.capture_fail_logged = False
        self.last_autopilot_start = 0.0
        self.until = None
        self.raw_until = str(self.cfg.get("until") or "").strip()
        if self.raw_until:
            try:
                parsed = datetime.fromisoformat(self.raw_until)
                if parsed.tzinfo is None:
                    parsed = parsed.astimezone()
                self.until = parsed
            except ValueError:
                self.until = None

    def log(self, text):
        line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}"
        print(line, flush=True)
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    # ---------- windows / power ----------
    def keep_awake(self):
        now = time.time()
        if now - self.last_power_touch > 25:
            try:
                kernel32.SetThreadExecutionState(
                    ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
            except Exception:  # noqa: BLE001
                pass
            self.last_power_touch = now

    # ---------- ffmpeg ----------
    def ffmpeg_ok(self):
        return bool(self.ffmpeg and Path(self.ffmpeg).exists())

    def video_cmd(self, titles, path):
        return [
            self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "gdigrab", "-framerate", "12", "-i", f"title={titles[0]}",
            "-f", "gdigrab", "-framerate", "12", "-i", f"title={titles[1]}",
            "-filter_complex", "[0:v][1:v]hstack=inputs=2[v]", "-map", "[v]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path),
        ]

    def shot_cmd(self, titles, path):
        return [
            self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "gdigrab", "-framerate", "2", "-i", f"title={titles[0]}",
            "-f", "gdigrab", "-framerate", "2", "-i", f"title={titles[1]}",
            "-filter_complex", "[0:v][1:v]hstack=inputs=2[v]", "-map", "[v]",
            "-frames:v", "1", "-update", "1", str(path),
        ]

    def grab_shot(self, titles, path):
        if not self.ffmpeg_ok() or len(titles) < 2:
            return False
        try:
            r = subprocess.run(self.shot_cmd(titles, path), timeout=25,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=CREATE_NO_WINDOW)
            return r.returncode == 0 and path.exists() and path.stat().st_size > 1000
        except Exception:  # noqa: BLE001
            return False

    def lobby_screenshot(self, round_no, name):
        """Скриншот лобби (открытые слоты): окна поднимаем наверх на момент снимка."""
        try:
            from PIL import ImageGrab
        except Exception:  # noqa: BLE001
            return False
        windows = enum_game_windows()
        if not windows:
            return False
        try:
            set_game_topmost(True)
            time.sleep(0.4)
            image = ImageGrab.grab(bbox=(10, 30, 1320, 547))
            path = self.shot_dir / f"{stamp()}-lobby-r{round_no:02d}-{safe_name(name)}.png"
            image.save(path)
            return path.exists()
        except Exception:  # noqa: BLE001
            return False
        finally:
            try:
                set_game_topmost(False)
            except Exception:  # noqa: BLE001
                pass

    # ---------- capture lifecycle ----------
    def begin_match(self, titles=None):
        if self.match is not None:
            self.end_match("новый матч")
        if titles is None:
            titles = []
            for _ in range(12):
                titles = bot_titles()
                if len(titles) >= 2:
                    break
                time.sleep(0.5)
        now = time.time()
        base = f"{stamp()}-r{self.round_no:02d}-{safe_name(self.game_name)}"
        self.match = {
            "round": self.round_no, "name": self.game_name,
            "start": now, "stamp": base, "titles": titles,
            "video_path": self.video_dir / f"{base}.mp4",
            "proc": None, "ff_log": None,
            "shot_count": 0, "next_shot": now + 3.0, "shot_failed": False,
        }
        if len(titles) >= 2 and self.ffmpeg_ok():
            try:
                self.match["ff_log"] = open(self.root / "night_ffmpeg.log", "ab")
                self.match["proc"] = subprocess.Popen(
                    self.video_cmd(titles, self.match["video_path"]),
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                    stderr=self.match["ff_log"], creationflags=CREATE_NO_WINDOW)
                self.log(f"видео: старт r{self.round_no} «{self.game_name}» "
                         f"{titles[0]} | {titles[1]} -> {self.match['video_path'].name}")
            except Exception as error:  # noqa: BLE001
                self.log(f"видео не запущено: {error!r}")
        else:
            self.log(f"видео не запущено: окна ботов не найдены ({titles!r})")
        self.capture_fail_logged = False

    def end_match(self, reason):
        match = self.match
        if not match:
            return
        # финальный кадр, пока окна ещё живы
        elapsed = int(time.time() - match["start"])
        if match.get("titles") and len(match["titles"]) >= 2:
            path = self.shot_dir / (
                f"{match['stamp']}-t{elapsed:03d}s.png")
            self.grab_shot(match["titles"], path)
        proc = match.get("proc")
        if proc is not None:
            try:
                if proc.poll() is None:
                    if proc.stdin:
                        proc.stdin.write(b"q")
                        proc.stdin.flush()
                    proc.wait(timeout=20)
            except Exception:  # noqa: BLE001
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:  # noqa: BLE001
                    pass
            try:
                if match.get("ff_log"):
                    match["ff_log"].close()
            except Exception:  # noqa: BLE001
                pass
            path = match["video_path"]
            size = path.stat().st_size if path.exists() else 0
            self.log(f"видео: стоп r{match['round']} «{match['name']}», "
                     f"{elapsed} с, {size // 1024} КБ; {reason[:80]}")
        else:
            self.log(f"матч r{match['round']} «{match['name']}» без видео; {reason[:80]}")
        self.match = None

    def tick_match(self):
        match = self.match
        if not match:
            return
        now = time.time()
        proc = match.get("proc")
        if proc is not None and proc.poll() is not None and not self.capture_fail_logged:
            self.capture_fail_logged = True
            self.log(f"ffmpeg завершился раньше времени (код {proc.returncode}); "
                     "видео этого матча может быть неполным")
        if now >= match["next_shot"] and match["shot_count"] < 40:
            elapsed = int(now - match["start"])
            path = self.shot_dir / f"{match['stamp']}-t{elapsed:03d}s.png"
            if self.grab_shot(match["titles"], path):
                match["shot_count"] += 1
                if not match["shot_failed"]:
                    self.log(f"скриншот r{match['round']} t={elapsed}s")
            else:
                match["shot_failed"] = True
            match["next_shot"] = now + 20.0

    # ---------- show.log ----------
    def handle_line(self, line):
        m = ROUND_RE.search(line)
        if m:
            if self.match is not None:
                self.end_match("начался новый раунд")
            self.round_no = int(m.group(1))
            self.game_name = m.group(2)
            self.host_bot = m.group(4)
            self.join_bot = m.group(6)
            self.lobby_due = None
            self.log(f"раунд {self.round_no}: «{self.game_name}» {self.host_bot} vs {self.join_bot}")
        if "джойнер в лобби; ждём" in line:
            self.lobby_due = time.time() + 8.0
            self.lobby_round = self.round_no
            self.lobby_name = self.game_name
        if "матч начался" in line:
            self.begin_match()
        if ("результат:" in line or "ошибка раунда" in line) and self.match is not None:
            self.end_match(line.strip())

    def read_log(self):
        if not self.log_path.exists():
            return
        try:
            lines = self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return
        if len(lines) < self.lines_seen:
            self.lines_seen = 0
        new_lines = lines[self.lines_seen:]
        self.lines_seen = len(lines)
        for line in new_lines:
            self.handle_line(line)

    def init_from_tail(self):
        """Подхватить уже идущий матч/лобби, не проигрывая старые строки лога."""
        if not self.log_path.exists():
            return
        try:
            lines = self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return
        self.lines_seen = len(lines)
        for line in lines:
            m = ROUND_RE.search(line)
            if m:
                self.round_no = int(m.group(1))
                self.game_name = m.group(2)
                self.host_bot = m.group(4)
                self.join_bot = m.group(6)
        last_started = max((i for i, l in enumerate(lines) if "матч начался" in l), default=-1)
        last_finished = max((i for i, l in enumerate(lines)
                             if "результат:" in l or "ошибка раунда" in l), default=-1)
        last_lobby = max((i for i, l in enumerate(lines)
                          if "джойнер в лобби; ждём" in l), default=-1)
        if last_started > last_finished:
            self.log(f"обнаружен идущий матч r{self.round_no} «{self.game_name}» — начинаю запись")
            self.begin_match()
        elif last_lobby > max(last_started, last_finished):
            self.lobby_due = time.time() + 3.0
            self.lobby_round = self.round_no
            self.lobby_name = self.game_name

    # ---------- watchdog ----------
    def run_ps(self, command):
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command", command],
                               capture_output=True, text=True, timeout=30,
                               encoding="utf-8", errors="replace",
                               creationflags=CREATE_NO_WINDOW)
            if r.returncode != 0:
                return None
            return r.stdout
        except Exception:  # noqa: BLE001
            return None

    def autopilot_pids(self):
        out = self.run_ps(
            "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' "
            "-and $_.CommandLine -like '*autopilot.py*' } | ForEach-Object { $_.ProcessId }")
        if out is None:
            return None
        return [int(x) for x in out.split() if x.strip().isdigit()]

    def kill_ai(self):
        for pid in (self.autopilot_pids() or []):
            subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=CREATE_NO_WINDOW)
        self.run_ps(
            "Get-Process StarCraft -ErrorAction SilentlyContinue | Stop-Process -Force; "
            "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' "
            "-and $_.CommandLine -like '*online_trainer.py*' } | ForEach-Object "
            "{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
        time.sleep(1.0)

    def start_autopilot(self):
        env = os.environ.copy()
        env["ARENA_SHOW_CONFIG"] = str(self.config_path)
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            out = open(self.root / "autopilot.out", "a", encoding="utf-8")
            err = open(self.root / "autopilot.err", "a", encoding="utf-8")
            proc = subprocess.Popen(
                [self.python, str(self.autopilot), "--max-rounds", "0"],
                cwd=str(self.repo_root), env=env, stdout=out, stderr=err,
                creationflags=DETACHED)
            self.last_autopilot_start = time.time()
            self.log(f"autopilot перезапущен: pid={proc.pid}")
        except Exception as error:  # noqa: BLE001
            self.log(f"не удалось запустить autopilot: {error!r}")

    def check_autopilot(self):
        now = time.time()
        if now - self.last_ps_check < 20:
            return
        self.last_ps_check = now
        pids = self.autopilot_pids()
        if pids is None:
            self.log("не удалось опросить процессы (PowerShell) — пропускаю проверку")
            return
        stale = 0.0
        try:
            stale = now - self.log_path.stat().st_mtime
        except OSError:
            pass
        if not pids:
            if now - self.last_autopilot_start < 20:
                return
            self.log("autopilot не найден — запускаю заново")
            self.kill_ai()
            self.start_autopilot()
        elif stale > 600:
            self.log(f"autopilot молчит {int(stale)} с — перезапускаю")
            self.kill_ai()
            if self.match is not None:
                self.end_match("перезапуск autopilot")
            self.start_autopilot()

    def http_ok(self):
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{self.http_port}/api/state.json", timeout=4) as r:
                data = json.loads(r.read(262144).decode("utf-8", errors="replace"))
                return isinstance(data, dict) and "generated_at" in data
        except Exception:  # noqa: BLE001
            return False

    def start_http(self):
        try:
            out = open(self.root / "http-stats.out", "a", encoding="utf-8")
            err = open(self.root / "http-stats.err", "a", encoding="utf-8")
            subprocess.Popen(
                [self.python, str(self.web_server), "--config", str(self.config_path),
                 "--port", str(self.http_port), "--host", "0.0.0.0"],
                cwd=str(self.repo_root), stdout=out, stderr=err, creationflags=DETACHED)
            self.log(f"веб-сервер результатов запущен на порту {self.http_port} (0.0.0.0)")
        except Exception as error:  # noqa: BLE001
            self.log(f"не удалось запустить веб-сервер: {error!r}")

    def check_http(self):
        now = time.time()
        if now - self.last_http_check < 30:
            return
        self.last_http_check = now
        if not self.http_ok():
            # снимаем старый статический http.server и зависший web_server
            self.run_ps(
                "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' "
                "-and ($_.CommandLine -like '*http.server*8791*' -or $_.CommandLine -like '*web_server.py*') } | ForEach-Object "
                "{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
            time.sleep(0.5)
            self.start_http()

    def strata_ok(self):
        try:
            with urllib.request.urlopen(self.strata_url, timeout=5) as r:
                r.read(256)
            return True
        except Exception:  # noqa: BLE001
            return False

    def check_strata(self):
        now = time.time()
        if now - self.last_strata_check < 60:
            return
        self.last_strata_check = now
        if self.strata_ok():
            return
        start_script = self.cfg.get("strata_start") or ""
        if not start_script:
            return
        if now - self.strata_started_at < 600:
            return
        self.strata_started_at = now
        strata_py = self.cfg.get("strata_python") or self.python
        try:
            out = open(self.root / "strata.out", "a", encoding="utf-8")
            err = open(self.root / "strata.err", "a", encoding="utf-8")
            subprocess.Popen([strata_py, start_script], cwd=str(Path(start_script).parent),
                             stdout=out, stderr=err, creationflags=DETACHED)
            self.log("Strata не отвечает — запускаю start_model.py")
        except Exception as error:  # noqa: BLE001
            self.log(f"не удалось запустить Strata: {error!r}")

    # ---------- внешний туннель на VPS ----------
    def tunnel_pids(self):
        out = self.run_ps(
            "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' "
            "-and $_.CommandLine -like '*vps_tunnel.py*' } | ForEach-Object { $_.ProcessId }")
        if out is None:
            return None
        return [int(x) for x in out.split() if x.strip().isdigit()]

    def check_tunnel(self):
        if not self.tunnel_enabled:
            return
        now = time.time()
        if now - self.last_tunnel_check < 60:
            return
        self.last_tunnel_check = now
        if not self.vps_tunnel.exists():
            return
        pids = self.tunnel_pids()
        if pids is None or pids:
            return
        try:
            out = open(self.root / "vps_tunnel.out", "a", encoding="utf-8")
            err = open(self.root / "vps_tunnel.err", "a", encoding="utf-8")
            subprocess.Popen(
                [self.python, str(self.vps_tunnel), "--config", str(self.config_path)],
                cwd=str(self.repo_root), stdout=out, stderr=err, creationflags=DETACHED)
            self.log(f"туннель на VPS запущен (порт {self.vps_remote_port} -> {self.http_port})")
        except Exception as error:  # noqa: BLE001
            self.log(f"не удалось запустить туннель на VPS: {error!r}")

    # ---------- disk space ----------
    def check_disk(self):
        now = time.time()
        if now - self.last_disk_check < 60:
            return
        self.last_disk_check = now
        anchor = self.root.anchor or "L:\\"
        try:
            usage = shutil.disk_usage(anchor)
        except OSError:
            return
        files = []
        for directory in (self.video_dir, self.shot_dir):
            try:
                for path in directory.iterdir():
                    if not path.is_file():
                        continue
                    try:
                        stat = path.stat()
                    except OSError:
                        continue
                    files.append((stat.st_mtime, stat.st_size, path))
            except OSError:
                continue
        media_bytes = sum(size for _, size, _ in files)
        budget = self.disk_budget_gb * 1024 ** 3
        low = self.disk_low_gb * 1024 ** 3
        videos = sorted([f for f in files if f[2].parent == self.video_dir], key=lambda f: f[0])
        shots = sorted([f for f in files if f[2].parent == self.shot_dir], key=lambda f: f[0])
        candidates = []
        if len(videos) > 12:
            candidates += videos[:len(videos) - 12]
        if len(shots) > 60:
            candidates += shots[:len(shots) - 60]
        candidates.sort(key=lambda f: f[0])
        freed = 0
        pruned = 0
        if media_bytes > budget or usage.free < low:
            target = budget * 0.85
            for mtime, size, path in candidates:
                if media_bytes <= target and usage.free >= low:
                    break
                try:
                    path.unlink()
                except OSError:
                    continue
                media_bytes -= size
                freed += size
                pruned += 1
                try:
                    usage = shutil.disk_usage(anchor)
                except OSError:
                    break
        if pruned:
            self.disk_pruned_total += pruned
            videos = [f for f in videos if f[2].exists()]
            shots = [f for f in shots if f[2].exists()]
            self.log(f"диск {anchor}: удалено старых медиа {pruned} файл(ов), освобождено {freed / 1024**3:.2f} ГБ; "
                     f"свободно {usage.free / 1024**3:.1f} ГБ, медиа {media_bytes / 1024**3:.2f} ГБ")
        status = {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "drive": anchor,
            "free_gb": round(usage.free / 1024**3, 2),
            "total_gb": round(usage.total / 1024**3, 1),
            "media_gb": round(media_bytes / 1024**3, 2),
            "budget_gb": self.disk_budget_gb,
            "low_gb": self.disk_low_gb,
            "videos": len(videos),
            "screenshots": len(shots),
            "pruned_last": pruned,
            "pruned_total": self.disk_pruned_total,
        }
        try:
            (self.root / "disk_status.json").write_text(
                json.dumps(status, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        if pruned or now - self.last_disk_log >= 600:
            self.last_disk_log = now
            self.log(f"диск {anchor}: свободно {usage.free / 1024**3:.1f} ГБ из {usage.total / 1024**3:.1f}; "
                     f"медиа {media_bytes / 1024**3:.2f} ГБ (видео {len(videos)}, кадров {len(shots)}); "
                     f"бюджет {self.disk_budget_gb} ГБ, порог {self.disk_low_gb} ГБ")

    # ---------- main loop ----------
    def run(self):
        if (self.root / "END_NIGHT").exists():
            print("END_NIGHT уже установлен — новогодние игры завершены", flush=True)
            return
        if self.stop_file.exists():
            self.log(f"найден {self.stop_file.name} — показ остановлен пользователем, не запускаюсь")
            return
        self.log(f"night_watch старт: show_dir={self.root}, ffmpeg={self.ffmpeg}, "
                 f"python={self.python}, until={self.until.isoformat() if self.until else 'нет'}")
        if self.raw_until and self.until is None:
            self.log(f"не удалось разобрать until={self.raw_until!r}")
        self.init_from_tail()
        while True:
            try:
                if self.stop_file.exists():
                    self.log(f"найден {self.stop_file.name} — наблюдатель останавливается")
                    self.kill_ai()
                    break
                if self.until is not None and datetime.now().astimezone() >= self.until:
                    self.log(f"наступил срок until={self.until.isoformat()} — завершаю новогодние игры")
                    if self.match is not None:
                        self.end_match("срок until")
                    self.kill_ai()
                    try:
                        (self.root / "END_NIGHT").write_text(
                            f"Новогодние игры завершены {datetime.now():%Y-%m-%d %H:%M:%S}\n",
                            encoding="utf-8")
                    except OSError:
                        pass
                    break
                self.keep_awake()
                self.read_log()
                self.tick_match()
                now = time.time()
                if self.lobby_due is not None and self.match is None and now >= self.lobby_due:
                    if self.lobby_screenshot(self.lobby_round, self.lobby_name):
                        self.log(f"скриншот лобби r{self.lobby_round}")
                    self.lobby_due = None
                self.check_autopilot()
                self.check_http()
                self.check_strata()
                self.check_tunnel()
                self.check_disk()
                time.sleep(1.5)
            except KeyboardInterrupt:
                break
            except Exception as error:  # noqa: BLE001
                self.log(f"ошибка наблюдателя: {error!r}")
                time.sleep(3)
        if self.match is not None:
            self.end_match("остановка наблюдателя")
        self.log("night_watch остановлен")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=os.environ.get("ARENA_SHOW_CONFIG")
                        or str(SCRIPT_DIR / "show.local.json"))
    args = parser.parse_args()
    watcher = NightWatch(args.config)
    # Один экземпляр наблюдателя: планировщик может запускать его каждые 5 минут.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    mutex = kernel.CreateMutexW(None, False, "Local\\AIBWArenaNightWatch")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        print("night_watch уже запущен — выхожу", flush=True)
        return
    watcher.run()


if __name__ == "__main__":
    main()
