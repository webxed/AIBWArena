"""Публикация свежих видео/скриншотов Новогодних игр в GitHub Release.

    python tools/show/media_publish.py --config L:\\aibwarena-show\\show.local.json

Один проход: загружает новые готовые видео (последние 12) и кадры матчей
(последние 48, без lobby-кадров), обновляет снимки статистики, удаляет
устаревшие ассеты. Постоянные обложки `gallery-*.png` из <show_dir>/media_gallery
не удаляются. Запускается по расписанию; мьютекс не даёт запустить два прохода.
"""
import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_REPO = "webxed/AIBWArena"
DEFAULT_TAG = "newyear-2026-media"
VIDEO_KEEP = 12
SHOT_KEEP = 48
STATS = ("leaderboard.md", "leaderboard.csv", "games.csv", "morning.md")
CREATE_NO_WINDOW = 0x08000000


class Publisher:
    def __init__(self, config_path):
        self.config_path = Path(config_path).resolve()
        self.cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.root = Path(self.cfg.get("show_dir", self.config_path.parent)).resolve()
        self.repo = self.cfg.get("media_repo") or DEFAULT_REPO
        self.tag = self.cfg.get("media_release_tag") or DEFAULT_TAG
        self.gh_bin = self.cfg.get("gh") or shutil.which("gh") or ""
        self.stats_dir = self.root / "stats"
        self.media_dir = self.stats_dir / "media"
        self.gallery_dir = self.root / "media_gallery"
        self.log_file = self.root / "media_publish.log"

    def log(self, text):
        line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}"
        print(line, flush=True)
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def gh(self, args, timeout=600):
        if not self.gh_bin:
            raise RuntimeError("gh CLI не найден (установите GitHub CLI или задайте gh в конфиге)")
        return subprocess.run(
            [self.gh_bin, *args], capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)

    def release_assets(self):
        r = self.gh(["release", "view", self.tag, "-R", self.repo, "--json", "assets"], timeout=90)
        if r.returncode != 0:
            raise RuntimeError(f"не читается релиз {self.tag}: {r.stderr.strip()[:300]}")
        data = json.loads(r.stdout or "{}")
        return {a["name"]: a for a in data.get("assets", [])}

    def local_media(self):
        videos = sorted(
            [p for p in (self.media_dir / "video").glob("*.mp4")
             if p.stat().st_size > 1_000_000],
            key=lambda p: p.stat().st_mtime, reverse=True)[:VIDEO_KEEP]
        shots = sorted(
            [p for p in (self.media_dir / "screenshots").glob("*.png")
             if "lobby" not in p.name.lower() and p.stat().st_size > 10_000],
            key=lambda p: p.stat().st_mtime, reverse=True)[:SHOT_KEEP]
        gallery = sorted(self.gallery_dir.glob("gallery-*.png")) if self.gallery_dir.exists() else []
        return videos, shots, gallery

    def upload(self, files, clobber=True, what=""):
        files = [str(p) for p in files if Path(p).exists()]
        if not files:
            return True
        args = ["release", "upload", self.tag, *files]
        if clobber:
            args.append("--clobber")
        args += ["-R", self.repo]
        try:
            r = self.gh(args, timeout=900)
        except Exception as error:  # noqa: BLE001
            self.log(f"ошибка загрузки {what}: {error!r}")
            return False
        if r.returncode != 0:
            self.log(f"gh upload {what} failed: {r.stderr.strip()[:300]}")
            return False
        self.log(f"загружено {what}: {len(files)} файл(ов)")
        return True

    def delete_asset(self, name):
        try:
            r = self.gh(["release", "delete-asset", self.tag, name, "-R", self.repo, "-y"], timeout=90)
            if r.returncode != 0:
                self.log(f"не удалось удалить {name}: {r.stderr.strip()[:200]}")
                return False
            return True
        except Exception as error:  # noqa: BLE001
            self.log(f"ошибка удаления {name}: {error!r}")
            return False

    def run(self):
        if (self.root / "STOP_NIGHT").exists():
            self.log("STOP_NIGHT установлен — публикация пропущена (показ остановлен)")
            return 0
        if not Path(self.gh_bin).exists() and not shutil.which(self.gh_bin):
            self.log(f"gh не найден: {self.gh_bin!r}")
            return 1
        assets = self.release_assets()
        videos, shots, gallery = self.local_media()
        desired_videos = {p.name for p in videos}
        desired_shots = {p.name for p in shots}

        new_videos = [p for p in videos if p.name not in assets]
        new_shots = [p for p in shots if p.name not in assets]
        new_gallery = [p for p in gallery if p.name not in assets]
        if new_videos:
            self.upload(new_videos, what="видео")
        if new_shots:
            self.upload(new_shots, what="скриншоты")
        if new_gallery:
            self.upload(new_gallery, what="обложки")

        stats = [self.stats_dir / name for name in STATS if (self.stats_dir / name).exists()]
        if stats:
            self.upload(stats, clobber=True, what="статистика")

        # удаляем устаревшие ассеты (последние N видео/кадров; gallery-* не трогаем)
        stale = []
        for name in assets:
            if name.startswith("gallery-") or name in STATS:
                continue
            if name.endswith(".mp4") and name not in desired_videos:
                stale.append(name)
            elif name.endswith(".png") and name not in desired_shots:
                stale.append(name)
        for name in stale:
            if self.delete_asset(name):
                self.log(f"удалён устаревший ассет {name}")
        self.log(f"готово: видео {len(videos)}/{len(assets)} в релизе, кадров {len(shots)}, "
                 f"новых видео {len(new_videos)}, новых кадров {len(new_shots)}, удалено {len(stale)}")
        return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=os.environ.get("ARENA_SHOW_CONFIG")
                        or str(SCRIPT_DIR / "show.local.json"))
    args = parser.parse_args()
    publisher = Publisher(args.config)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    mutex = kernel.CreateMutexW(None, False, "Local\\AIBWArenaMediaPublish")
    if ctypes.get_last_error() == 183:
        print("media_publish уже запущен — выхожу", flush=True)
        return 0
    try:
        return publisher.run()
    except Exception as error:  # noqa: BLE001
        publisher.log(f"ошибка публикации: {error!r}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
