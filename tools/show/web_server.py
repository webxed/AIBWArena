"""Локальный live-веб сервер AIBWArena (результаты, скриншоты, видео, диск).

    python tools/show/web_server.py --config L:\\aibwarena-show\\show.local.json --port 8791

Отдаёт:
  /                    — живая страница (обновляется каждые 2 с через /api/state.json)
  /api/state.json      — текущий раунд, зачёт, последние игры, скриншоты, видео, диск
  /media/screenshots/<файл>, /media/video/<файл> — медиа (без копирования на GitHub)
  /gallery/<файл>      — постоянные обложки
  /stats/<файл>        — сгенерированная show_stats.py статистика

Слушает 0.0.0.0 (доступен по IP машины, например http://192.168.200.108:8791/).
Никаких внешних зависимостей — только стандартная библиотека.
"""
import argparse
import json
import os
import re
import shutil
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

SCRIPT_DIR = Path(__file__).resolve().parent

BOT_STATUS = {
    "ArenaBot.dll": "status_arena.txt",
    "RushBot.dll": "status_rush.txt",
    "ProtossBot.dll": "status_protoss.txt",
    "ZergBot.dll": "status_zerg.txt",
    "ZergBotEasy.dll": "status_zerg.txt",
}
ROUND_RE = re.compile(r"^=== раунд (\d+): «([^»]+)» (.*?); хост (\S+) \((\w+)\) vs джойнер (\S+) \((\w+)\) ===")
TS_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\] (.*)$")
SHOT_NAME_RE = re.compile(r"^(\d{8})-(\d{6})-(.*)$")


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


def read_tail(path, max_bytes=262144):
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - max_bytes))
            data = handle.read()
        return data.decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []


def read_jsonl(path, limit=400):
    games = []
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    games.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []
    return games[-limit:]


def parse_status_file(path):
    data = {}
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        try:
            data[key] = int(value)
        except ValueError:
            data[key] = value
    return data


def human_mb(size_bytes):
    return round(size_bytes / (1024.0 * 1024.0), 1)


class State:
    def __init__(self, config_path, ttl=1.5):
        self.config_path = Path(config_path).resolve()
        self.cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.root = Path(self.cfg.get("show_dir", self.config_path.parent)).resolve()
        self.stats_dir = self.root / "stats"
        self.video_dir = self.stats_dir / "media" / "video"
        self.shot_dir = self.stats_dir / "media" / "screenshots"
        self.gallery_dir = self.root / "media_gallery"
        self.host_results = Path(self.cfg.get("host_game", "")) / "bwapi-data" / "results"
        self.join_results = Path(self.cfg.get("join_game", "")) / "bwapi-data" / "results"
        self.games_file = self.root / "games.jsonl"
        self.log_file = self.root / "show.log"
        self.until_raw = str(self.cfg.get("until") or "")
        self.until = None
        if self.until_raw:
            try:
                parsed = datetime.fromisoformat(self.until_raw)
                if parsed.tzinfo is None:
                    parsed = parsed.astimezone()
                self.until = parsed
            except ValueError:
                self.until = None
        self.ttl = ttl
        self._cache = None
        self._cache_ts = 0.0

    # ---------- round / phase from show.log ----------
    def current_round(self, now):
        lines = read_tail(self.log_file)
        entries = []
        for line in lines:
            match = TS_RE.match(line)
            if match:
                try:
                    ts = datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue
                entries.append((ts, match.group(2)))
        header_index = -1
        header = None
        for i, (ts, msg) in enumerate(entries):
            match = ROUND_RE.match(msg)
            if match:
                header_index = i
                header = match
        if header is None:
            return {"no": 0, "game_name": "", "map": "", "phase": "нет данных",
                    "phase_key": "none", "elapsed_s": None}
        info = {
            "no": int(header.group(1)),
            "game_name": header.group(2),
            "map": header.group(3),
            "host_bot": header.group(4),
            "host_race": header.group(5),
            "join_bot": header.group(6),
            "join_race": header.group(7),
            "phase": "подготовка",
            "phase_key": "prep",
            "elapsed_s": None,
            "wait_remaining": None,
        }
        for ts, msg in entries[header_index + 1:]:
            if "хост вошёл в канал" in msg:
                info["phase"] = "хост в канале"
            elif "создана кнопками Create/OK" in msg:
                info["phase"] = "лобби создано"
            elif "слот 2 (Top) закрыт" in msg:
                info["phase"] = "подключается второй бот"
            elif "джойнер в лобби" in msg:
                wait = 90
                match = re.search(r"ждём (\d+) с", msg)
                if match:
                    wait = int(match.group(1))
                left = max(0, wait - int((now - ts).total_seconds()))
                info["phase"] = f"ждём игроков ({left} с)"
                info["phase_key"] = "waiting"
                info["wait_remaining"] = left
            elif "нажат OK/Start" in msg:
                info["phase"] = "старт матча"
                info["phase_key"] = "starting"
            elif msg.strip() == "матч начался":
                info["phase"] = "идёт матч"
                info["phase_key"] = "match"
                info["started_at"] = ts.strftime("%Y-%m-%d %H:%M:%S")
                info["elapsed_s"] = int((now - ts).total_seconds())
            elif msg.startswith("результат:"):
                info["phase"] = "матч завершён"
                info["phase_key"] = "finished"
                match = re.search(r"~(\d+) с", msg)
                if match:
                    info["elapsed_s"] = int(match.group(1))
            elif "обучение по этому матчу" in msg and info["phase_key"] == "finished":
                pass
        if info["phase_key"] == "waiting" and info.get("wait_remaining") == 0:
            info["phase"] = "ждём игроков"
        return info

    # ---------- live bot statuses ----------
    def live_bots(self, rnd):
        bots = []
        for role, bot_key, race_key, results in (
                ("host", "host_bot", "host_race", self.host_results),
                ("join", "join_bot", "join_race", self.join_results)):
            bot = rnd.get(bot_key, "")
            if not bot:
                continue
            status_name = BOT_STATUS.get(bot)
            status = parse_status_file(results / status_name) if status_name else None
            bots.append({
                "role": role,
                "label": f"{bot.replace('.dll', '')} ({rnd.get(race_key, '')})",
                "status": status,
            })
        return bots

    # ---------- media ----------
    def _media_list(self, directory, suffix, limit, kind):
        items = []
        total_count = 0
        total_bytes = 0
        try:
            entries = list(directory.iterdir())
        except OSError:
            entries = []
        files = []
        for path in entries:
            if not path.is_file() or path.suffix.lower() != suffix:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            files.append((stat.st_mtime, stat.st_size, path))
            total_count += 1
            total_bytes += stat.st_size
        files.sort(key=lambda item: item[0], reverse=True)
        now = time.time()
        for mtime, size, path in files[:limit]:
            stamp = datetime.fromtimestamp(mtime)
            match = SHOT_NAME_RE.match(path.stem)
            if match:
                caption = match.group(2)[:2] + ":" + match.group(2)[2:4] + ":" + match.group(2)[4:6]
                rest = match.group(3)
                caption = caption + " · " + rest.replace("-", " ")
            else:
                caption = stamp.strftime("%H:%M:%S")
            items.append({
                "name": path.name,
                "url": f"/media/{kind}/{path.name}",
                "time": stamp.strftime("%H:%M:%S"),
                "age_s": int(now - mtime),
                "size_mb": human_mb(size),
                "lobby": "lobby" in path.name.lower(),
                "caption": caption,
            })
        return items, total_count, total_bytes

    # ---------- disk ----------
    def disk_info(self):
        def usage(anchor):
            try:
                du = shutil.disk_usage(anchor)
                return {
                    "free_gb": round(du.free / 1024 ** 3, 2),
                    "total_gb": round(du.total / 1024 ** 3, 1),
                    "used_pct": round(100.0 * du.used / du.total, 1) if du.total else 0,
                }
            except OSError:
                return None
        info = {
            "show": usage(self.root.anchor or "L:\\"),
            "system": usage(os.environ.get("SystemDrive", "C:") + "\\"),
        }
        try:
            status = json.loads((self.root / "disk_status.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            status = {}
        if status:
            info["watch"] = status
        return info

    # ---------- aggregate ----------
    def snapshot(self):
        now = time.time()
        if self._cache is not None and now - self._cache_ts < self.ttl:
            return self._cache

        now_dt = datetime.now()
        rnd = self.current_round(now_dt)
        games = read_jsonl(self.games_file)
        table = {}
        for game in games:
            for role in ("host", "join"):
                bot = str(game.get(role + "_bot") or "")
                if not bot:
                    continue
                name = bot.replace(".dll", "")
                row = table.setdefault(name, {
                    "bot": name, "race": game.get(role + "_race", ""), "games": 0,
                    "wins": 0, "losses": 0, "draws": 0, "score_sum": 0,
                    "dur_sum": 0, "timeouts": 0,
                })
                row["games"] += 1
                winner = game.get(role + "_winner")
                if winner == 1:
                    row["wins"] += 1
                elif winner == 0:
                    row["losses"] += 1
                else:
                    row["draws"] += 1
                try:
                    row["score_sum"] += int(game.get(role + "_score") or 0)
                except (TypeError, ValueError):
                    pass
                try:
                    row["dur_sum"] += int(game.get("duration_approx_s") or 0)
                except (TypeError, ValueError):
                    pass
                if game.get("timed_out"):
                    row["timeouts"] += 1
        leaderboard = []
        for row in table.values():
            row["winrate"] = round(row["wins"] / row["games"], 3) if row["games"] else 0.0
            row["avg_score"] = round(row["score_sum"] / row["games"], 1) if row["games"] else 0.0
            row["avg_duration_s"] = round(row["dur_sum"] / row["games"], 0) if row["games"] else 0
            leaderboard.append(row)
        leaderboard.sort(key=lambda r: (-r["wins"], -r["winrate"], -r["avg_score"], r["bot"]))

        recent = []
        for game in reversed(games[-25:]):
            started = str(game.get("started_at") or "")
            recent.append({
                "round": game.get("round"),
                "game_name": game.get("game_name"),
                "map": game.get("map"),
                "host_bot": str(game.get("host_bot") or "").replace(".dll", ""),
                "host_race": game.get("host_race"),
                "join_bot": str(game.get("join_bot") or "").replace(".dll", ""),
                "join_race": game.get("join_race"),
                "host_winner": game.get("host_winner"),
                "join_winner": game.get("join_winner"),
                "host_score": game.get("host_score"),
                "join_score": game.get("join_score"),
                "duration_approx_s": game.get("duration_approx_s"),
                "timed_out": bool(game.get("timed_out")),
                "started_at": started[11:19] if len(started) >= 19 else started,
            })
        total_duration = sum(int(g.get("duration_approx_s") or 0) for g in games)
        totals = {
            "games": len(games),
            "avg_duration_s": round(total_duration / len(games)) if games else 0,
            "timeouts": sum(1 for g in games if g.get("timed_out")),
            "bots": len(table),
            "timeouts_note": "на таймауте победитель определяется по силе армии/экономики",
        }

        shots, shot_count, shot_bytes = self._media_list(self.shot_dir, ".png", 18, "screenshots")
        videos, video_count, video_bytes = self._media_list(self.video_dir, ".mp4", 10, "video")
        days_left = None
        if self.until is not None:
            days_left = round((self.until - now_dt.astimezone()).total_seconds() / 86400.0, 2)

        state = {
            "generated_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "time": now_dt.strftime("%H:%M:%S"),
            "season": "Новогодние игры 2026–2027",
            "until": self.until_raw,
            "days_left": days_left,
            "flags": {
                "stop": (self.root / "STOP_NIGHT").exists(),
                "end_night": (self.root / "END_NIGHT").exists(),
            },
            "round": rnd,
            "live": self.live_bots(rnd),
            "leaderboard": leaderboard,
            "totals": totals,
            "games": recent,
            "screenshots": shots,
            "videos": videos,
            "media": {
                "screenshots": shot_count,
                "videos": video_count,
                "screenshots_mb": human_mb(shot_bytes),
                "videos_mb": human_mb(video_bytes),
                "total_mb": human_mb(shot_bytes + video_bytes),
            },
            "disk": self.disk_info(),
        }
        self._cache = state
        self._cache_ts = now
        return state


LIVE_HTML = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AIBWArena — Новогодние игры 2026–2027</title>
<style>
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; background: #0b0e14; color: #d7dde8; font-family: "Segoe UI", Roboto, Arial, sans-serif; }
a { color: #7cc4ff; text-decoration: none; }
a:hover { text-decoration: underline; }
header { padding: 14px 20px 8px; border-bottom: 1px solid #223; background: #101622; position: sticky; top: 0; z-index: 5; }
h1 { margin: 0 0 4px; font-size: 20px; letter-spacing: .3px; }
h2 { margin: 0 0 8px; font-size: 15px; color: #9fb3c8; text-transform: uppercase; letter-spacing: 1px; }
#statusline { font-size: 13px; color: #9fb3c8; }
main { max-width: 1240px; margin: 0 auto; padding: 14px 16px 40px; display: grid; gap: 16px; }
section { background: #101622; border: 1px solid #1e2940; border-radius: 10px; padding: 12px 14px; }
.muted { color: #7d8da3; font-size: 12px; }
.phase { display: inline-block; background: #183153; border: 1px solid #2b5b8f; padding: 2px 8px; border-radius: 20px; font-size: 13px; margin: 2px 0 6px; }
.gamehead { font-size: 18px; font-weight: 600; margin-bottom: 2px; }
.bots { font-size: 14px; color: #cfd8e3; margin-bottom: 6px; }
.livebots { display: flex; flex-wrap: wrap; gap: 8px; margin: 8px 0 4px; }
.pill { background: #162033; border: 1px solid #263853; border-radius: 6px; padding: 4px 8px; font-size: 12px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { text-align: left; padding: 5px 7px; border-bottom: 1px solid #1c2740; white-space: nowrap; }
th { color: #8fa3ba; font-weight: 600; }
tr:first-child td { }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 10px; }
figure { margin: 0; background: #0d1320; border: 1px solid #1c2940; border-radius: 8px; overflow: hidden; }
figure img { width: 100%; display: block; aspect-ratio: 1280 / 480; object-fit: cover; background: #000; }
figcaption { padding: 5px 8px; font-size: 12px; color: #9fb3c8; }
.vid { padding: 3px 0; font-size: 13px; }
.warn { color: #ffb86b; }
.ok { color: #8be28b; }
footer { max-width: 1240px; margin: 0 auto; padding: 0 16px 20px; font-size: 12px; color: #7d8da3; }
@media (max-width: 720px) { table { font-size: 11px; } th, td { padding: 4px 4px; } }
</style>
</head>
<body>
<header>
  <h1>AIBWArena — Новогодние игры 2026–2027</h1>
  <div id="statusline">загрузка…</div>
</header>
<main>
  <section id="live">
    <h2>Сейчас</h2>
    <div id="livebox" class="muted">загрузка…</div>
  </section>
  <section>
    <h2>Зачётная таблица</h2>
    <div id="leaderboard" style="overflow-x:auto"></div>
  </section>
  <section>
    <h2>Последние игры</h2>
    <div id="games" style="overflow-x:auto"></div>
  </section>
  <section>
    <h2>Скриншоты в реальном времени <span id="shotcount" class="muted"></span></h2>
    <div id="shots" class="grid"></div>
  </section>
  <section>
    <h2>Видео матчей</h2>
    <div id="videos"></div>
  </section>
  <section>
    <h2>Диск и медиа</h2>
    <div id="disk" class="muted"></div>
  </section>
</main>
<footer>
  Страница обновляется каждые 2 секунды автоматически · <a href="/stats/index.html">полная статистика (show_stats)</a> · <a href="/stats/leaderboard.md">leaderboard.md</a> · <a href="/stats/games.csv">games.csv</a>
</footer>
<script>
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g,
  (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function botName(b) { return String(b || '').replace('.dll', ''); }

function render(s) {
  const r = s.round || {};
  const flag = s.flags || {};
  const st = $('statusline');
  st.innerHTML = 'обновлено ' + esc(s.time) + ' · ' +
    (flag.stop ? '<span class="warn">⏸ СТОП-флаг (показ остановлен)</span>' : '<span class="ok">▶ показ идёт</span>') +
    (r.no ? ' · раунд ' + r.no + ' «' + esc(r.game_name) + '»' : '') +
    (s.days_left !== null && s.days_left !== undefined ? ' · до конца марафона ' + s.days_left.toFixed(2) + ' дн.' : '');

  let h = '';
  if (r.no) {
    h += '<div class="gamehead">Раунд ' + r.no + ' · «' + esc(r.game_name) + '»</div>';
    h += '<div class="muted">карта: ' + esc(r.map || '') + '</div>';
    h += '<div class="phase">' + esc(r.phase || '') + (r.elapsed_s !== null && r.elapsed_s !== undefined ? ' · ' + r.elapsed_s + ' с' : '') + '</div>';
    h += '<div class="bots">' + esc(botName(r.host_bot)) + ' (' + esc(r.host_race) + ') vs ' + esc(botName(r.join_bot)) + ' (' + esc(r.join_race) + ')</div>';
  } else {
    h += '<div class="muted">пока нет данных о текущем раунде</div>';
  }
  if (s.live && s.live.length) {
    h += '<div class="livebots">';
    for (const b of s.live) {
      const x = b.status || {};
      const parts = [];
      if (x.workers !== undefined) parts.push('рабочих ' + x.workers);
      if (x.army !== undefined) parts.push('армия ' + x.army);
      if (x.buildings !== undefined) parts.push('зданий ' + x.buildings);
      if (x.lings !== undefined) parts.push('лингов ' + x.lings);
      if (x.sunken !== undefined) parts.push('sunken ' + x.sunken);
      if (x.spore !== undefined) parts.push('spore ' + x.spore);
      if (x.minerals !== undefined) parts.push('мин ' + x.minerals);
      if (x.frame !== undefined) parts.push('кадр ' + x.frame);
      h += '<span class="pill"><b>' + esc(b.label) + '</b> ' + esc(parts.join(' · ') || 'нет данных') + '</span>';
    }
    h += '</div>';
  }
  if (flag.end_night) h += '<div class="warn">Марафон завершён (END_NIGHT)</div>';
  $('livebox').innerHTML = h;

  const lb = s.leaderboard || [];
  let t = '<table><thead><tr><th>#</th><th>Бот</th><th>Раса</th><th>Игр</th><th>Побед</th><th>Поражений</th><th>Winrate</th><th>Ср. счёт</th><th>Ср. длит.</th></tr></thead><tbody>';
  lb.forEach((b, i) => {
    t += '<tr><td>' + (i + 1) + '</td><td><b>' + esc(b.bot) + '</b></td><td>' + esc(b.race) + '</td><td>' + b.games +
      '</td><td>' + b.wins + '</td><td>' + b.losses + '</td><td>' + (b.winrate * 100).toFixed(0) + '%</td><td>' +
      (b.avg_score || 0).toFixed(1) + '</td><td>' + Math.round(b.avg_duration_s || 0) + ' с</td></tr>';
  });
  t += '</tbody></table>';
  if (!lb.length) t += '<div class="muted">игр пока нет</div>';
  $('leaderboard').innerHTML = t;

  const games = s.games || [];
  let g = '<table><thead><tr><th>Время</th><th>Игра</th><th>Хост</th><th>Джойнер</th><th>Победитель</th><th>Счёт</th><th>Длит.</th></tr></thead><tbody>';
  for (const x of games) {
    const winner = x.host_winner === 1 ? botName(x.host_bot) : (x.join_winner === 1 ? botName(x.join_bot) : 'ничья');
    g += '<tr><td>' + esc(x.started_at || '') + '</td><td>«' + esc(x.game_name) + '»</td><td>' + esc(botName(x.host_bot)) + ' (' + esc(x.host_race) + ')</td><td>' +
      esc(botName(x.join_bot)) + ' (' + esc(x.join_race) + ')</td><td><b>' + esc(winner) + '</b></td><td>' + esc(x.host_score) + ' : ' + esc(x.join_score) +
      '</td><td>' + esc(x.duration_approx_s) + ' с' + (x.timed_out ? ' (таймаут)' : '') + '</td></tr>';
  }
  g += '</tbody></table>';
  if (!games.length) g += '<div class="muted">игр пока нет</div>';
  $('games').innerHTML = g;

  const media = s.media || {};
  $('shotcount').textContent = '(всего ' + (media.screenshots || 0) + ' · ' + (media.screenshots_mb || 0) + ' МБ)';
  let sh = '';
  for (const p of (s.screenshots || [])) {
    sh += '<figure><a href="' + p.url + '" target="_blank"><img loading="lazy" src="' + p.url + '" alt="' + esc(p.name) + '"></a>' +
      '<figcaption>' + esc(p.caption || p.time) + (p.lobby ? ' · лобби' : '') + ' · ' + p.size_mb + ' МБ</figcaption></figure>';
  }
  $('shots').innerHTML = sh || '<div class="muted">скриншотов пока нет</div>';

  let v = '';
  for (const p of (s.videos || [])) {
    v += '<div class="vid"><a href="' + p.url + '" target="_blank">▶ ' + esc(p.name) + '</a> <span class="muted">' + esc(p.time) + ' · ' + p.size_mb + ' МБ</span></div>';
  }
  $('videos').innerHTML = v || '<div class="muted">видео пока нет</div>';

  const d = s.disk || {};
  const show = d.show || {};
  const sys = d.system || {};
  const watch = d.watch || {};
  let dh = '';
  dh += '<div>Медиа: видео ' + (media.videos || 0) + ' (' + (media.videos_mb || 0) + ' МБ), скриншотов ' + (media.screenshots || 0) + ' (' + (media.screenshots_mb || 0) + ' МБ), всего ' + (media.total_mb || 0) + ' МБ' + (watch.budget_gb ? ' · бюджет ' + watch.budget_gb + ' ГБ' : '') + '</div>';
  if (show.free_gb !== undefined) dh += '<div>Диск показа (L:): свободно <b>' + show.free_gb + ' ГБ</b> из ' + show.total_gb + ' ГБ (' + show.used_pct + '% занято)</div>';
  if (sys.free_gb !== undefined) dh += '<div>Системный диск (C:): свободно <b>' + sys.free_gb + ' ГБ</b> из ' + sys.total_gb + ' ГБ (' + sys.used_pct + '% занято)</div>';
  if (watch.time) dh += '<div class="muted">проверка диска наблюдателем: ' + esc(watch.time) + (watch.pruned_last ? ' · удалено файлов: ' + watch.pruned_last : '') + '</div>';
  $('disk').innerHTML = dh;
}

async function refresh() {
  try {
    const r = await fetch('/api/state.json', { cache: 'no-store' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    render(await r.json());
  } catch (e) {
    $('statusline').textContent = 'нет связи с сервером: ' + e;
  }
}
refresh();
setInterval(refresh, 2000);
</script>
</body>
</html>
"""


def make_handler(state, root):
    class Handler(BaseHTTPRequestHandler):
        server_version = "AIBWArenaLive/1.0"

        def log_message(self, fmt, *args):  # тише в логах
            pass

        def _send(self, code, body=b"", content_type="text/plain; charset=utf-8", headers=None):
            if isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if headers:
                for key, value in headers.items():
                    self.send_header(key, value)
            self.end_headers()
            if self.command != "HEAD":
                try:
                    self.wfile.write(body)
                except (ConnectionResetError, BrokenPipeError):
                    pass

        def _file(self, base_dir, name):
            if not name or "/" in name or "\\" in name or name in (".", ".."):
                return self._send(404, "not found")
            path = (base_dir / name).resolve()
            try:
                path.relative_to(base_dir.resolve())
            except ValueError:
                return self._send(404, "not found")
            if not path.is_file():
                return self._send(404, "not found")
            try:
                data = path.read_bytes()
            except OSError:
                return self._send(500, "read error")
            content_type = "application/octet-stream"
            suffix = path.suffix.lower()
            if suffix == ".png":
                content_type = "image/png"
            elif suffix == ".jpg" or suffix == ".jpeg":
                content_type = "image/jpeg"
            elif suffix == ".mp4":
                content_type = "video/mp4"
            elif suffix == ".html":
                content_type = "text/html; charset=utf-8"
            elif suffix == ".json":
                content_type = "application/json; charset=utf-8"
            elif suffix == ".md" or suffix == ".csv":
                content_type = "text/plain; charset=utf-8"
            self._send(200, data, content_type, headers={"Cache-Control": "public, max-age=20"})

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/" or path == "/index.html":
                return self._send(200, LIVE_HTML, "text/html; charset=utf-8",
                                  headers={"Cache-Control": "no-store"})
            if path == "/api/state.json":
                try:
                    body = json.dumps(state.snapshot(), ensure_ascii=False)
                except Exception as error:  # noqa: BLE001
                    return self._send(500, json.dumps({"error": repr(error)}),
                                      "application/json; charset=utf-8")
                return self._send(200, body, "application/json; charset=utf-8",
                                  headers={"Cache-Control": "no-store"})
            if path == "/favicon.ico":
                return self._send(204, b"")
            parts = [unquote(p) for p in path.split("/") if p]
            if len(parts) >= 3 and parts[0] == "media":
                kind = parts[1]
                if kind == "screenshots":
                    return self._file(state.shot_dir, parts[2])
                if kind == "video":
                    return self._file(state.video_dir, parts[2])
                return self._send(404, "not found")
            if len(parts) >= 2 and parts[0] == "gallery":
                return self._file(state.gallery_dir, parts[1])
            if len(parts) >= 2 and parts[0] == "stats":
                return self._file(state.stats_dir, parts[1])
            return self._send(404, "not found")

        def do_HEAD(self):
            return self.do_GET()

    return Handler


def lan_ip():
    try:
        import socket
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:  # noqa: BLE001
        return "0.0.0.0"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()
    config_path = Path(args.config).resolve() if args.config else default_config()
    try:
        cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except OSError:
        cfg = {}
    port = args.port or int(cfg.get("http_port") or 8791)
    state = State(config_path)
    handler = make_handler(state, state.root)
    server = ThreadingHTTPServer((args.host, port), handler)
    server.daemon_threads = True
    print(f"AIBWArena live: http://127.0.0.1:{port}/  (LAN: http://{lan_ip()}:{port}/)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
