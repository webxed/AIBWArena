"""Статистика шоу из games.jsonl (fallback rounds.jsonl).

    python tools/show/show_stats.py <show_dir>

Пишет в <show_dir>/stats/:
  index.html      — самодостаточная страница (автообновление 30 с), видео/скриншоты
  leaderboard.csv — зачётная таблица ботов (для Excel)
  leaderboard.md  — та же таблица в Markdown
  games.csv       — все игры с результатами и остатками
"""
import csv
import html
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path


def bot_name(dll):
    name = str(dll or "—")
    return re.sub(r"\.dll$", "", name, flags=re.I) or "—"


def load_games(show_dir):
    for filename in ("games.jsonl", "rounds.jsonl"):
        path = Path(show_dir) / filename
        if not path.exists():
            continue
        games = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                games.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        if games or filename == "games.jsonl":
            return games
    return []


def outcome(game):
    hw, jw = game.get("host_winner"), game.get("join_winner")
    if hw == 1 and jw != 1:
        return "host"
    if jw == 1 and hw != 1:
        return "join"
    tw = str(game.get("timeout_winner") or "")
    if "хост" in tw:
        return "host"
    if "джойнер" in tw:
        return "join"
    return "draw"


def parse_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def write_tables(out_dir, games, leaderboard, total, avg_duration, timeouts, updated):
    """CSV и Markdown-зачётки рядом с HTML."""
    lb_csv = out_dir / "leaderboard.csv"
    with open(lb_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["bot", "team", "games", "wins", "losses", "draws",
                    "winrate_pct", "avg_score", "avg_duration_s", "timeouts"])
        for r in leaderboard:
            w.writerow([
                r["bot"], r["team"], r["games"], r["wins"], r["losses"], r["draws"],
                f"{r['winrate']:.1f}",
                "" if r["avg_score"] is None else f"{r['avg_score']:.1f}",
                "" if r["avg_duration"] is None else f"{r['avg_duration']:.0f}",
                r["timeouts"],
            ])

    games_csv = out_dir / "games.csv"
    with open(games_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "started_at", "game_name", "map", "host_bot", "host_team", "host_winner",
            "host_score", "host_workers", "host_army", "host_buildings",
            "join_bot", "join_team", "join_winner", "join_score",
            "join_workers", "join_army", "join_buildings",
            "duration_s", "timed_out", "finish",
        ])
        for g in games:
            res = outcome(g)
            if g.get("timed_out"):
                finish = "timeout"
            elif res == "draw":
                finish = "draw"
            else:
                finish = "finish"
            w.writerow([
                str(g.get("started_at") or "").replace("T", " ")[:19],
                g.get("game_name") or "", g.get("map") or "",
                bot_name(g.get("host_bot")), g.get("host_team") or "",
                g.get("host_winner", ""), g.get("host_score", ""),
                g.get("host_workers", ""), g.get("host_army", ""), g.get("host_buildings", ""),
                bot_name(g.get("join_bot")), g.get("join_team") or "",
                g.get("join_winner", ""), g.get("join_score", ""),
                g.get("join_workers", ""), g.get("join_army", ""), g.get("join_buildings", ""),
                parse_int(g.get("duration_approx_s")), bool(g.get("timed_out")), finish,
            ])

    md = [
        "# AIBWArena — зачётная таблица (Новогодние игры 2026–2027)",
        "",
        f"Обновлено: {updated}",
        "",
        f"Игр: **{total}** · средняя длительность: **{avg_duration} с** · "
        f"таймаутов: **{timeouts}** · ботов: **{len(leaderboard)}**",
        "",
        "| # | Бот | Команда | Игр | Побед | Поражений | Ничьих | Winrate | Ср. счёт | Ср. длительность | Таймаутов |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for i, r in enumerate(leaderboard, 1):
        avg_score = "—" if r["avg_score"] is None else f"{r['avg_score']:.1f}"
        avg_dur = "—" if r["avg_duration"] is None else f"{r['avg_duration']:.0f} с"
        md.append(
            f"| {i} | {r['bot']} | {r['team']} | {r['games']} | {r['wins']} | "
            f"{r['losses']} | {r['draws']} | {r['winrate']:.1f}% | {avg_score} | "
            f"{avg_dur} | {r['timeouts']} |"
        )
    (out_dir / "leaderboard.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def render(show_dir):
    show_dir = Path(show_dir)
    games = load_games(show_dir)
    stats = defaultdict(lambda: {"games": 0, "wins": 0, "losses": 0, "draws": 0,
                                 "scores": [], "durations": [], "timeouts": 0, "teams": set()})

    def add(bot, team, result, score, duration, timed_out):
        row = stats[bot]
        row["games"] += 1
        row["wins" if result == "win" else "losses" if result == "loss" else "draws"] += 1
        if isinstance(score, (int, float)):
            row["scores"].append(score)
        if isinstance(duration, (int, float)):
            row["durations"].append(duration)
        if timed_out:
            row["timeouts"] += 1
        if team:
            row["teams"].add(str(team))

    rows = []
    for game in reversed(games):
        res = outcome(game)
        hb, jb = bot_name(game.get("host_bot")), bot_name(game.get("join_bot"))
        ht, jt = game.get("host_team") or "—", game.get("join_team") or "—"
        duration = parse_int(game.get("duration_approx_s"))
        timed_out = bool(game.get("timed_out"))
        add(hb, ht, "win" if res == "host" else "loss" if res == "join" else "draw",
            game.get("host_score"), duration, timed_out)
        add(jb, jt, "win" if res == "join" else "loss" if res == "host" else "draw",
            game.get("join_score"), duration, timed_out)
        winner = hb if res == "host" else jb if res == "join" else "ничья"
        score = ""
        if game.get("host_score") is not None or game.get("join_score") is not None:
            score = f"{game.get('host_score', '—')} : {game.get('join_score', '—')}"
        started = str(game.get("started_at") or "").replace("T", " ")[:19]
        rows.append({
            "time": started, "name": game.get("game_name") or "—", "map": game.get("map") or "—",
            "top": f"{hb} ({ht})", "bottom": f"{jb} ({jt})",
            "winner": winner, "duration": f"{duration} с" if duration else "—",
            "score": score or "—",
            "finish": "таймаут по ресурсам" if timed_out else ("финиш" if res != "draw" else "ничья"),
        })

    leaderboard = []
    for bot, row in stats.items():
        played = row["games"]
        winrate = (100.0 * row["wins"] / played) if played else 0.0
        leaderboard.append({
            "bot": bot, "team": ", ".join(sorted(row["teams"])) or "—", "games": played,
            "wins": row["wins"], "losses": row["losses"], "draws": row["draws"],
            "winrate": winrate,
            "avg_score": sum(row["scores"]) / len(row["scores"]) if row["scores"] else None,
            "avg_duration": sum(row["durations"]) / len(row["durations"]) if row["durations"] else None,
            "timeouts": row["timeouts"],
        })
    leaderboard.sort(key=lambda x: (-x["wins"], -x["winrate"], -x["games"]))

    total = len(games)
    durations = [parse_int(g.get("duration_approx_s")) for g in games if g.get("duration_approx_s")]
    avg_duration = int(sum(durations) / len(durations)) if durations else 0
    timeouts = sum(1 for g in games if g.get("timed_out"))
    updated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    out_dir = show_dir / "stats"
    out_dir.mkdir(parents=True, exist_ok=True)
    write_tables(out_dir, games, leaderboard, total, avg_duration, timeouts, updated)

    def esc(value):
        return html.escape(str(value))

    leader_parts = []
    for r in leaderboard:
        avg_score = "—" if r["avg_score"] is None else f"{r['avg_score']:.1f}"
        avg_dur = "—" if r["avg_duration"] is None else f"{r['avg_duration']:.0f} с"
        leader_parts.append(
            f"<tr><td><b>{esc(r['bot'])}</b></td><td>{esc(r['team'])}</td><td>{r['games']}</td>"
            f"<td class='win'>{r['wins']}</td><td class='loss'>{r['losses']}</td><td>{r['draws']}</td>"
            f"<td>{r['winrate']:.1f}%</td><td>{avg_score}</td><td>{avg_dur}</td>"
            f"<td>{r['timeouts']}</td></tr>"
        )
    leader_rows = "".join(leader_parts) or "<tr><td colspan='10' class='empty'>Пока нет данных</td></tr>"

    game_rows = "".join(
        f"<tr><td>{esc(r['time'])}</td><td><b>{esc(r['name'])}</b></td><td>{esc(r['map'])}</td>"
        f"<td>{esc(r['top'])}</td><td>{esc(r['bottom'])}</td><td class='win'>{esc(r['winner'])}</td>"
        f"<td>{esc(r['duration'])}</td><td>{esc(r['score'])}</td><td>{esc(r['finish'])}</td></tr>"
        for r in rows[:50]
    ) or "<tr><td colspan='9' class='empty'>Пока нет сыгранных матчей</td></tr>"

    # Медиа, накопленные ночным наблюдателем (stats/media/{video,screenshots})
    media_dir = out_dir / "media"
    videos = sorted((media_dir / "video").glob("*.mp4"),
                    key=lambda p: p.stat().st_mtime, reverse=True)[:12] if (media_dir / "video").exists() else []
    shots = sorted((media_dir / "screenshots").glob("*.png"),
                   key=lambda p: p.stat().st_mtime, reverse=True)[:18] if (media_dir / "screenshots").exists() else []
    video_html = "".join(
        f"<li><a href='media/video/{esc(p.name)}'>{esc(p.name)}</a> "
        f"<span class='muted'>{p.stat().st_size // 1024} КБ</span></li>"
        for p in videos
    )
    if not video_html:
        video_html = "<li class='muted'>Видео ещё не записано</li>"
    shots_html = "".join(
        f"<a href='media/screenshots/{esc(p.name)}' target='_blank'>"
        f"<img src='media/screenshots/{esc(p.name)}' alt='{esc(p.name)}' loading='lazy'></a>"
        for p in shots
    ) or "<div class='muted'>Скриншотов ещё нет</div>"

    # Единый утренний отчёт: зачётка + последние игры + медиа.
    video_total = len(list((media_dir / "video").glob("*.mp4"))) if (media_dir / "video").exists() else 0
    shot_total = len(list((media_dir / "screenshots").glob("*.png"))) if (media_dir / "screenshots").exists() else 0
    morning = [
        "# AIBWArena — Новогодние игры 2026–2027: отчёт",
        "",
        f"Обновлено: {updated}",
        "",
        "Период: 31.12.2026 — 10.01.2027 (10 суток)",
        "",
        f"Игр: **{total}** · средняя длительность: **{avg_duration} с** · "
        f"таймаутов: **{timeouts}** · ботов: **{len(leaderboard)}** · "
        f"видео: **{video_total}** · скриншотов: **{shot_total}**",
        "",
        "## Зачётная таблица",
        "",
        "| # | Бот | Команда | Игр | Побед | Поражений | Ничьих | Winrate | Ср. счёт | Ср. длительность | Таймаутов |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for i, r in enumerate(leaderboard, 1):
        avg_score = "—" if r["avg_score"] is None else f"{r['avg_score']:.1f}"
        avg_dur = "—" if r["avg_duration"] is None else f"{r['avg_duration']:.0f} с"
        morning.append(
            f"| {i} | {r['bot']} | {r['team']} | {r['games']} | {r['wins']} | "
            f"{r['losses']} | {r['draws']} | {r['winrate']:.1f}% | {avg_score} | "
            f"{avg_dur} | {r['timeouts']} |"
        )
    morning += ["", "## Последние игры", "",
                "| Время | Игра | Карта | Top | Bottom | Победитель | Длительность | Счёт | Исход |",
                "|---|---|---|---|---|---|---:|---|---|"]
    for r in rows[:30]:
        morning.append(
            f"| {r['time']} | {r['name']} | {r['map']} | {r['top']} | {r['bottom']} | "
            f"{r['winner']} | {r['duration']} | {r['score']} | {r['finish']} |"
        )
    morning += ["", "## Видео (последние)", ""]
    morning += [f"- [{p.name}](media/video/{p.name}) — {p.stat().st_size // 1024} КБ" for p in videos] or ["- пока нет"]
    morning += ["", "## Скриншоты (последние)", ""]
    morning += [f"- [{p.name}](media/screenshots/{p.name})" for p in shots] or ["- пока нет"]
    (out_dir / "morning.md").write_text("\n".join(morning) + "\n", encoding="utf-8")

    page = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="30">
<title>AIBWArena — Новогодние игры 2026–2027 · статистика</title>
<style>
:root {{ --bg:#0b1020; --card:#141b2d; --line:#26314a; --fg:#e8edf7; --muted:#93a0bb; --accent:#55d6ff; --win:#65e08a; --loss:#ff7b7b; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; padding:28px 18px 60px; background:linear-gradient(180deg,#0b1020,#0e1527 60%,#0b1020); color:var(--fg); font:14px/1.5 "Segoe UI",system-ui,sans-serif; }}
.wrap {{ max-width:1200px; margin:0 auto; }}
h1 {{ margin:0 0 4px; font-size:26px; letter-spacing:.3px; }}
h1 span {{ color:var(--accent); }}
.sub {{ color:var(--muted); margin-bottom:22px; font-size:13px; }}
.cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:12px; margin-bottom:22px; }}
.card {{ background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px 16px; }}
.card .k {{ color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.6px; }}
.card .v {{ font-size:24px; font-weight:700; margin-top:3px; }}
table {{ width:100%; border-collapse:collapse; background:var(--card); border:1px solid var(--line); border-radius:12px; overflow:hidden; font-size:13px; }}
th {{ text-align:left; padding:9px 10px; background:#19233a; color:var(--muted); font-weight:600; font-size:11px; text-transform:uppercase; letter-spacing:.5px; }}
td {{ padding:8px 10px; border-top:1px solid var(--line); vertical-align:top; }}
tr:hover td {{ background:#18223a; }}
.win {{ color:var(--win); font-weight:600; }}
.loss {{ color:var(--loss); }}
.empty {{ text-align:center; color:var(--muted); padding:22px; }}
.section {{ margin-top:26px; }}
.section h2 {{ font-size:16px; margin:0 0 10px; color:var(--accent); }}
.scroll {{ overflow-x:auto; }}
.muted {{ color:var(--muted); }}
.videos {{ margin:0; padding-left:18px; }}
.videos li {{ margin:4px 0; }}
a {{ color:var(--accent); }}
.shots {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(260px,1fr)); gap:10px; }}
.shots img {{ width:100%; border:1px solid var(--line); border-radius:8px; display:block; }}
footer {{ margin-top:26px; color:var(--muted); font-size:12px; }}
</style>
</head>
<body>
<div class="wrap">
<h1>AIBWArena <span>— Новогодние игры 2026–2027</span></h1>
<div class="sub">31.12.2026 — 10.01.2027 · автообновление каждые 30 секунд · обновлено {esc(updated)} · источник: games.jsonl ·
<a href="morning.md">утренний отчёт .md</a> · <a href="leaderboard.md">зачётка .md</a> ·
<a href="leaderboard.csv">.csv</a> · <a href="games.csv">игры .csv</a></div>
<div class="cards">
  <div class="card"><div class="k">Игр</div><div class="v">{total}</div></div>
  <div class="card"><div class="k">Средняя длительность</div><div class="v">{avg_duration} с</div></div>
  <div class="card"><div class="k">Таймаутов</div><div class="v">{timeouts}</div></div>
  <div class="card"><div class="k">Ботов</div><div class="v">{len(stats)}</div></div>
</div>
<div class="section">
<h2>Зачётная таблица ботов</h2>
<div class="scroll"><table>
<thead><tr><th>Бот</th><th>Команда</th><th>Игр</th><th>Побед</th><th>Поражений</th><th>Ничьих</th><th>Winrate</th><th>Ср. счёт</th><th>Ср. длительность</th><th>Таймаутов</th></tr></thead>
<tbody>{leader_rows}</tbody>
</table></div>
</div>
<div class="section">
<h2>Последние игры</h2>
<div class="scroll"><table>
<thead><tr><th>Время</th><th>Игра</th><th>Карта</th><th>Top</th><th>Bottom</th><th>Победитель</th><th>Длительность</th><th>Счёт</th><th>Исход</th></tr></thead>
<tbody>{game_rows}</tbody>
</table></div>
</div>
<div class="section">
<h2>Видео игр</h2>
<ul class="videos">{video_html}</ul>
</div>
<div class="section">
<h2>Скриншоты</h2>
<div class="shots">{shots_html}</div>
</div>
<footer>AIBWArena Show · статистика ведётся по матчам PvPGN · лобби 2×2, боты 1×1 + открытые слоты для игроков</footer>
</div>
</body>
</html>"""
    out = out_dir / "index.html"
    out.write_text(page, encoding="utf-8")
    return out


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    print(render(target))
