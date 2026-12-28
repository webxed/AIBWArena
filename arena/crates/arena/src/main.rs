//! Арена Brood War: один консольный движок для матчей, арбитра и отчётов.
//!
//! Команды:
//!   arena status                     — что сейчас с игрой и результатами
//!   arena match [--timeout N]        — один матч двух ботов и отчёт
//!   arena test  [--matches N]        — серия матчей, таблица и статистика
//!   arena host [--map M] [--slots N] — поднять только хоста (для ручной игры)
//!   arena help                       — эта справка

use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::thread::sleep;
use std::time::{Duration, Instant, SystemTime};

const BWHEADLESS: &str = r"tools\bwheadless\bwheadless.exe";
const DEFAULT_MAP: &str = r"maps\(2)Boxer.scm";
const REFEREE_MAP: &str = r"maps\(4)Blood Bath.scm";
const TEST_MAPS: &[&str] = &[
    r"maps\(2)Boxer.scm",
    r"maps\(2)Bottleneck.scm",
    r"maps\(2)Challenger.scm",
    r"maps\(2)Road War.scm",
];

struct Config {
    game_dir: PathBuf,
    bwheadless: PathBuf,
    run_dir: PathBuf,
}

impl Config {
    fn load() -> Self {
        let game_dir = env::var("SC_GAME_DIR")
            .map(PathBuf::from)
            .unwrap_or_else(|_| PathBuf::from(r"C:\Program Files (x86)\Starcraft"));
        let bwheadless = env::var("SC_BWHEADLESS")
            .map(PathBuf::from)
            .unwrap_or_else(|_| PathBuf::from(BWHEADLESS));
        let run_dir = env::var("SC_RUN_DIR")
            .map(PathBuf::from)
            .unwrap_or_else(|_| PathBuf::from("matches"));
        Config { game_dir, bwheadless, run_dir }
    }

    fn results(&self) -> PathBuf {
        self.game_dir.join("bwapi-data").join("results")
    }

    fn ini(&self) -> PathBuf {
        self.game_dir.join("bwapi-data").join("bwapi.ini")
    }

    fn replays(&self) -> PathBuf {
        self.game_dir.join("Maps").join("replays")
    }
}

/// Все карты игры: относительные пути от папки игры (maps\...).
fn game_maps(cfg: &Config) -> Vec<String> {
    fn walk(dir: &Path, out: &mut Vec<PathBuf>) {
        if let Ok(entries) = fs::read_dir(dir) {
            for entry in entries.flatten() {
                let path = entry.path();
                if path.is_dir() {
                    walk(&path, out);
                } else if let Some(ext) = path.extension().and_then(|e| e.to_str()) {
                    let ext = ext.to_ascii_lowercase();
                    if ext == "scm" || ext == "scx" {
                        out.push(path);
                    }
                }
            }
        }
    }
    let mut files = Vec::new();
    walk(&cfg.game_dir.join("maps"), &mut files);
    files.sort();
    files
        .into_iter()
        .filter_map(|p| {
            p.strip_prefix(&cfg.game_dir)
                .ok()
                .map(|r| r.to_string_lossy().replace('/', "\\"))
        })
        .collect()
}

/// Число игроков из имени карты: "(2)Boxer.scm" -> 2.
fn map_players(map: &str) -> Option<u32> {
    let name = map.rsplit(['\\', '/']).next()?;
    name.strip_prefix('(')?.split(')').next()?.parse().ok()
}

/// Карта из набора игры: preferred, если есть; иначе карта с тем же числом игроков,
/// иначе любая карта (в полной установке карты в maps\, в минимальной — в maps\BroodWar\...).
fn pick_map(cfg: &Config, preferred: &str) -> String {
    if cfg.game_dir.join(preferred).is_file() {
        return preferred.to_string();
    }
    let maps = game_maps(cfg);
    if let Some(want) = map_players(preferred) {
        if let Some(m) = maps.iter().find(|m| map_players(m) == Some(want)) {
            return m.clone();
        }
        if let Some(m) = maps.iter().find(|m| map_players(m).map_or(false, |n| n >= want)) {
            return m.clone();
        }
    }
    maps.into_iter().next().unwrap_or_else(|| preferred.to_string())
}

fn stamp() -> String {
    let secs = SystemTime::now()
        .duration_since(SystemTime::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    format!("{secs}")
}

fn read_key(path: &Path, key: &str) -> Option<i64> {
    let text = fs::read_to_string(path).ok()?;
    for line in text.lines() {
        if let Some(rest) = line.strip_prefix(&format!("{key}=")) {
            return rest.trim().parse().ok();
        }
    }
    None
}

fn read_player(path: &Path) -> Option<String> {
    let text = fs::read_to_string(path).ok()?;
    for line in text.lines() {
        if let Some(name) = line.trim().strip_prefix("player=") {
            return Some(name.to_string());
        }
    }
    None
}

fn kill_leftovers() {
    for name in ["StarCraft", "bwheadless", "Chaoslauncher"] {
        let _ = Command::new("taskkill")
            .args(["/F", "/IM", &format!("{name}.exe")])
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
    }
}

fn count_starcraft() -> usize {
    match Command::new("tasklist")
        .args(["/FI", "IMAGENAME eq StarCraft.exe", "/NH"])
        .output()
    {
        Ok(out) => String::from_utf8_lossy(&out.stdout)
            .to_lowercase()
            .matches("starcraft.exe")
            .count(),
        Err(_) => 0,
    }
}

fn clean_results(cfg: &Config) {
    fs::create_dir_all(cfg.results()).ok();
    if let Ok(entries) = fs::read_dir(cfg.results()) {
        for entry in entries.flatten() {
            // Характеры ботов (bot_params_*.txt) — не результаты: их бережём,
            // боты читают их при onStart.
            if entry.file_name().to_string_lossy().starts_with("bot_params_") {
                continue;
            }
            let _ = fs::remove_file(entry.path());
        }
    }
}

fn write_ini_with(cfg: &Config, map: &str, bots: &[String]) -> std::io::Result<()> {
    let path = cfg.ini();
    let text = fs::read_to_string(&path)?;
    let mut out = String::new();
    for line in text.lines() {
        let trimmed = line.trim_start();
        if trimmed.starts_with("auto_menu") {
            out.push_str("auto_menu = OFF\n");
        } else if trimmed.starts_with("drop_players") {
            out.push_str("drop_players = OFF\n");
        } else if trimmed.starts_with("map ") || trimmed.starts_with("map=") {
            out.push_str(&format!("map = {map}\n"));
        } else if trimmed.starts_with("ai ") || trimmed.starts_with("ai=") {
            out.push_str(&format!("ai     = {}\n", bots.join(", ")));
        } else {
            out.push_str(line);
            out.push('\n');
        }
    }
    fs::write(path, out)
}

fn spawn_bwheadless(
    cfg: &Config,
    host: bool,
    name: &str,
    map: &str,
    slots: usize,
    log_name: &str,
    race: &str,
) -> std::io::Result<Child> {
    let exe = cfg.game_dir.join("StarCraft.exe");
    let mut args = vec![
        "-e".to_string(),
        exe.display().to_string(),
        "-r".to_string(),
        race.to_string(),
        "-n".to_string(),
        name.to_string(),
        "-g".to_string(),
        "arena".to_string(),
        "-l".to_string(),
        r"bwapi-data\BWAPI.dll".to_string(),
        "--localpc".to_string(),
        "--installpath".to_string(),
        cfg.game_dir.display().to_string(),
    ];
    if host {
        args.push("-h".to_string());
        args.push("-m".to_string());
        args.push(map.to_string());
        args.push("--slots".to_string());
        args.push(slots.to_string());
        args.push("--minplayers".to_string());
        args.push(slots.to_string());
    } else {
        args.push("-j".to_string());
    }
    let out = fs::File::create(cfg.run_dir.join(log_name))?;
    let err = out.try_clone()?;
    Command::new(&cfg.bwheadless)
        .args(args)
        .current_dir(&cfg.game_dir)
        .stdout(out)
        .stderr(err)
        .spawn()
}

fn newest_replay(cfg: &Config, since: SystemTime) -> Option<PathBuf> {
    let mut best: Option<(SystemTime, PathBuf)> = None;
    let mut stack = vec![cfg.replays()];
    while let Some(dir) = stack.pop() {
        let Ok(entries) = fs::read_dir(&dir) else { continue };
        for entry in entries.flatten() {
            let path = entry.path();
            if path.is_dir() {
                stack.push(path);
                continue;
            }
            if path.extension().map(|e| e != "rep").unwrap_or(true) {
                continue;
            }
            let Ok(meta) = entry.metadata() else { continue };
            let Ok(modified) = meta.modified() else { continue };
            if modified < since {
                continue;
            }
            if best.as_ref().map(|(t, _)| modified > *t).unwrap_or(true) {
                best = Some((modified, path));
            }
        }
    }
    best.map(|(_, path)| path)
}

#[derive(Default)]
struct MatchResult {
    map: String,
    outcome: String,
    winner: Option<String>,
    duration_secs: u64,
    result_files: usize,
    replay: Option<PathBuf>,
    arena_buildings: Option<i64>,
    rush_buildings: Option<i64>,
    arena_army: Option<i64>,
    rush_army: Option<i64>,
    top: Option<(String, i64)>,
}

fn default_bots() -> Vec<String> {
    vec![
        "bwapi-data/AI/ArenaBot.dll".to_string(),
        "bwapi-data/AI/RushBot.dll".to_string(),
        "bwapi-data/AI/RefBot.dll".to_string(),
    ]
}

fn write_ini(cfg: &Config, map: &str) -> std::io::Result<()> {
    write_ini_with(cfg, map, &default_bots())
}

fn write_ini_referee(cfg: &Config, map: &str) -> std::io::Result<()> {
    write_ini_referee_with(cfg, map, &default_bots())
}

fn bot_name(path: &str) -> String {
    let file = path.rsplit('/').next().unwrap_or(path);
    file.trim_end_matches(".dll").to_string()
}

fn run_match(cfg: &Config, map: &str, timeout_min: u64, slots: usize, bots: &[String], races: (&str, &str)) -> MatchResult {
    let name_a = bot_name(&bots[0]);
    let name_b = bot_name(&bots[1]);
    kill_leftovers();
    sleep(Duration::from_secs(3));
    clean_results(cfg);

    if let Err(err) = write_ini_with(cfg, map, bots) {
        eprintln!("не могу записать bwapi.ini: {err}");
        return MatchResult { map: map.to_string(), outcome: "config-error".into(), ..Default::default() };
    }

    let started_at = SystemTime::now();
    let started = Instant::now();
    if let Err(err) = spawn_bwheadless(cfg, true, &name_a, map, slots, "arena_host.log", races.0) {
        eprintln!("не удалось запустить хоста: {err}");
        return MatchResult { map: map.to_string(), outcome: "spawn-error".into(), ..Default::default() };
    }
    sleep(Duration::from_secs(8));
    if let Err(err) = spawn_bwheadless(cfg, false, &name_b, map, slots, "arena_guest.log", races.1) {
        eprintln!("не удалось запустить гостя: {err}");
        kill_leftovers();
        return MatchResult { map: map.to_string(), outcome: "spawn-error".into(), ..Default::default() };
    }

    let deadline = started + Duration::from_secs(timeout_min * 60);
    let mut outcome = "timeout";
    while Instant::now() < deadline {
        sleep(Duration::from_secs(5));
        if count_starcraft() == 0 {
            outcome = "finished";
            break;
        }
    }
    if outcome == "timeout" {
        kill_leftovers();
    }
    let duration_secs = started.elapsed().as_secs();
    sleep(Duration::from_secs(2));

    let results = cfg.results();
    let mut result_files = 0;
    let mut winner = None;
    if let Ok(entries) = fs::read_dir(&results) {
        for entry in entries.flatten() {
            let name = entry.file_name().to_string_lossy().to_string();
            if !name.starts_with("result_") {
                continue;
            }
            result_files += 1;
            let path = entry.path();
            let body = fs::read_to_string(&path).unwrap_or_default();
            if body.lines().any(|l| l.trim() == "winner=1") {
                winner = read_player(&path);
            }
        }
    }

    // Очки по всем статусам: имя берём из имени файла (status_<бот>.txt)
    let mut top: Option<(String, i64)> = None;
    let mut scores: Vec<(String, i64)> = Vec::new();
    if let Ok(entries) = fs::read_dir(&results) {
        for entry in entries.flatten() {
            let file_name = entry.file_name().to_string_lossy().to_string();
            if !file_name.starts_with("status_") || !file_name.ends_with(".txt") { continue; }
            let stem = file_name.trim_start_matches("status_").trim_end_matches(".txt").to_string();
            let label = match stem.as_str() {
                "arena" => "ArenaBot".to_string(),
                "rush" => "RushBot".to_string(),
                "protoss" => "ProtossBot".to_string(),
                "bridge" => "BridgeBot".to_string(),
                other => other.to_string(),
            };
            let path = entry.path();
            let army = read_key(&path, "army").unwrap_or(0);
            let buildings = read_key(&path, "buildings").unwrap_or(0);
            let minerals = read_key(&path, "minerals").unwrap_or(0);
            scores.push((label, army * 2 + buildings * 3 + minerals / 100));
        }
    }
    for (label, score) in &scores {
        if top.as_ref().map(|(_, best)| score > best).unwrap_or(true) {
            top = Some((label.clone(), *score));
        }
    }
    let arena_status = results.join("status_arena.txt");
    let rush_status = results.join("status_rush.txt");
    MatchResult {
        map: map.to_string(),
        outcome: outcome.to_string(),
        winner,
        duration_secs,
        result_files,
        replay: newest_replay(cfg, started_at),
        arena_buildings: read_key(&arena_status, "buildings"),
        rush_buildings: read_key(&rush_status, "buildings"),
        arena_army: read_key(&arena_status, "army"),
        rush_army: read_key(&rush_status, "army"),
        top,
    }
}

fn verdict(result: &MatchResult) -> String {
    if let Some(name) = &result.winner {
        return format!("побеждает {name}");
    }
    if let Some((name, score)) = &result.top {
        return format!("{name} по очкам ({score}) — таймаут");
    }
    match (result.arena_buildings, result.rush_buildings) {
        (Some(a), Some(r)) if a > r => "ArenaBot по зданиям".into(),
        (Some(a), Some(r)) if r > a => "RushBot по зданиям".into(),
        (Some(_), Some(_)) => "ничья".into(),
        _ => "не определён".into(),
    }
}

fn cmd_status(cfg: &Config) -> i32 {
    println!("игра:      {}", cfg.game_dir.display());
    println!("результаты: {}", cfg.results().display());
    match fs::read_dir(cfg.results()) {
        Ok(entries) => {
            let mut any = false;
            for entry in entries.flatten() {
                let name = entry.file_name().to_string_lossy().to_string();
                if !name.starts_with("status_")
                    && !name.starts_with("result_")
                    && !name.starts_with("ref_")
                {
                    continue;
                }
                any = true;
                let body = fs::read_to_string(entry.path()).unwrap_or_default();
                println!("  {name}: {}", body.trim().replace('\n', "; "));
            }
            if !any {
                println!("  (файлов нет — матч не запускался)");
            }
        }
        Err(err) => {
            eprintln!("не могу прочитать каталог результатов: {err}");
            return 1;
        }
    }
    0
}

fn cmd_match(cfg: &Config, map: &str, timeout_min: u64, slots: usize, bots: &[String], races: (&str, &str)) -> i32 {
    fs::create_dir_all(&cfg.run_dir).ok();
    let report_path = cfg.run_dir.join(format!("match-{}.md", stamp()));
    let result = run_match(cfg, map, timeout_min, slots, bots, races);
    let verdict = verdict(&result);

    let mut lines = String::new();
    lines.push_str(&format!("# Матч BW\n\n- карта: {}\n", result.map));
    lines.push_str(&format!("- длительность: {} с\n", result.duration_secs));
    lines.push_str(&format!("- файлов результата: {}\n", result.result_files));
    lines.push_str(&format!(
        "- ArenaBot: армия={:?} здания={:?}\n",
        result.arena_army, result.arena_buildings
    ));
    lines.push_str(&format!(
        "- RushBot:  армия={:?} здания={:?}\n",
        result.rush_army, result.rush_buildings
    ));
    lines.push_str(&format!("- итог: {}\n", result.outcome));
    lines.push_str(&format!("- победитель: {verdict}\n"));
    match &result.replay {
        Some(path) => lines.push_str(&format!("- повтор: {}\n", path.display())),
        None => lines.push_str("- повтор: не найден\n"),
    }
    let _ = fs::write(&report_path, lines);

    println!("карта: {}", result.map);
    println!("длительность: {} с", result.duration_secs);
    println!("файлов результата: {}", result.result_files);
    println!("итог: {}", result.outcome);
    println!("победитель: {verdict}");
    if let Some(path) = &result.replay {
        println!("повтор: {}", path.display());
    }
    println!("отчёт: {}", report_path.display());
    kill_leftovers();
    0
}

fn cmd_test(cfg: &Config, matches: usize, timeout_min: u64, slots: usize, bots: &[String], races: (&str, &str)) -> i32 {
    fs::create_dir_all(&cfg.run_dir).ok();
    let report_path = cfg.run_dir.join(format!("test-{}.md", stamp()));
    let mut rows: Vec<MatchResult> = Vec::new();

    for i in 0..matches {
        let map = pick_map(cfg, TEST_MAPS[i % TEST_MAPS.len()]);
        println!("--- матч {}/{}: {map}", i + 1, matches);
        let result = run_match(cfg, &map, timeout_min, slots, bots, races);
        println!(
            "    {} с, итог {}, победитель: {}",
            result.duration_secs,
            result.outcome,
            verdict(&result)
        );
        rows.push(result);
        sleep(Duration::from_secs(3));
    }

    let finished = rows.iter().filter(|r| r.outcome == "finished").count();
    let with_result = rows.iter().filter(|r| r.result_files > 0).count();
    let with_replay = rows.iter().filter(|r| r.replay.is_some()).count();
    let arena_wins = rows
        .iter()
        .filter(|r| r.winner.as_deref() == Some("ArenaBot"))
        .count();
    let rush_wins = rows
        .iter()
        .filter(|r| r.winner.as_deref() == Some("RushBot"))
        .count();
    let avg = if rows.is_empty() {
        0
    } else {
        rows.iter().map(|r| r.duration_secs).sum::<u64>() / rows.len() as u64
    };

    let mut text = String::new();
    text.push_str(&format!("# Серия локальных тестов ({matches} матчей)\n\n"));
    text.push_str("| # | карта | длительность, с | итог | победитель | здания A/R |\n");
    text.push_str("| --- | --- | --- | --- | --- | --- |\n");
    for (i, row) in rows.iter().enumerate() {
        text.push_str(&format!(
            "| {} | {} | {} | {} | {} | {:?}/{:?} |\n",
            i + 1,
            row.map,
            row.duration_secs,
            row.outcome,
            verdict(row),
            row.arena_buildings,
            row.rush_buildings
        ));
    }
    text.push_str(&format!(
        "\nИтоги: завершились сами {finished}/{matches}, с файлом результата {with_result}/{matches}, \
         с повтором {with_replay}/{matches}, побед ArenaBot {arena_wins}, RushBot {rush_wins}, \
         средняя длительность {avg} с.\n"
    ));
    let _ = fs::write(&report_path, &text);

    println!("\n=== серия ===");
    for (i, row) in rows.iter().enumerate() {
        println!(
            "{:2}. {:<28} {:>4} с  {:<9} {}",
            i + 1,
            row.map,
            row.duration_secs,
            row.outcome,
            verdict(row)
        );
    }
    println!(
        "завершились сами: {finished}/{matches}, с результатом: {with_result}/{matches}, с повтором: {with_replay}/{matches}"
    );
    println!("побед ArenaBot: {arena_wins}, RushBot: {rush_wins}, средняя длительность: {avg} с");
    println!("отчёт: {}", report_path.display());
    kill_leftovers();
    0
}

fn launcher_path() -> PathBuf {
    env::var("SC_LAUNCHER")
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from(r"C:\Program Files (x86)\Chaoslauncher\Chaoslauncher - MultiInstance.exe"))
}

fn run_helper(args: &[&str]) -> bool {
    let exe = match std::env::current_exe() {
        Ok(exe) => exe.with_file_name("arena-win.exe"),
        Err(_) => PathBuf::from("arena-win.exe"),
    };
    match Command::new(exe).args(args).output() {
        Ok(out) => {
            if !out.stdout.is_empty() {
                print!("{}", String::from_utf8_lossy(&out.stdout));
            }
            out.status.success()
        }
        Err(err) => {
            eprintln!("arena-win: {err}");
            false
        }
    }
}

fn game_window_alive() -> bool {
    run_helper(&["find-windows", "--min-width", "400"])
}

fn count_game_windows() -> usize {
    // Сколько окон игры сейчас на экране — для ожидания по факту, а не по таймеру
    let exe = match std::env::current_exe() {
        Ok(exe) => exe.with_file_name("arena-win.exe"),
        Err(_) => PathBuf::from("arena-win.exe"),
    };
    match Command::new(exe).args(["find-windows", "--min-width", "400"]).output() {
        Ok(out) => String::from_utf8_lossy(&out.stdout)
            .lines()
            .filter(|line| line.contains("SWarClass"))
            .count(),
        Err(_) => 0,
    }
}

fn click_game(x: i32, y: i32) -> bool {
    run_helper(&["click", "--x", &x.to_string(), "--y", &y.to_string()])
}

fn write_ini_referee_with(cfg: &Config, map: &str, bots: &[String]) -> std::io::Result<()> {
    let path = cfg.ini();
    let text = fs::read_to_string(&path)?;
    let mut out = String::new();
    for line in text.lines() {
        let trimmed = line.trim_start();
        if trimmed.starts_with("auto_menu") {
            out.push_str("auto_menu = OFF\n");
        } else if trimmed.starts_with("lan_mode") {
            out.push_str("lan_mode = Local PC\n");
        } else if trimmed.starts_with("game ") || trimmed.starts_with("game=") {
            out.push_str("game = JOIN_FIRST\n");
        } else if trimmed.starts_with("drop_players") {
            out.push_str("drop_players = OFF\n");
        } else if trimmed.starts_with("map ") || trimmed.starts_with("map=") {
            out.push_str(&format!("map = {map}\n"));
        } else if trimmed.starts_with("ai ") || trimmed.starts_with("ai=") {
            out.push_str(&format!("ai     = {}\n", bots.join(", ")));
        } else {
            out.push_str(line);
            out.push('\n');
        }
    }
    fs::write(path, out)
}

fn cmd_referee(cfg: &Config, map: &str, timeout_min: u64, slots: usize, ref_headless: bool) -> i32 {
    fs::create_dir_all(&cfg.run_dir).ok();
    let report_path = cfg.run_dir.join(format!("referee-{}.md", stamp()));

    kill_leftovers();
    sleep(Duration::from_secs(3));
    clean_results(cfg);
    if let Err(err) = write_ini_referee(cfg, map) {
        eprintln!("не могу записать bwapi.ini: {err}");
        return 1;
    }

    let started = Instant::now();
    println!("запуск: хост ArenaBot (headless)");
    if spawn_bwheadless(cfg, true, "ArenaBot", map, slots, "ref_host.log", "Terran").is_err() {
        eprintln!("не удалось запустить хоста");
        return 1;
    }
    sleep(Duration::from_secs(8));
    println!("запуск: гость RushBot (headless)");
    if spawn_bwheadless(cfg, false, "RushBot", map, slots, "ref_guest.log", "Terran").is_err() {
        eprintln!("не удалось запустить гостя");
        kill_leftovers();
        return 1;
    }
    sleep(Duration::from_secs(8));

    if ref_headless {
        // Арбитр третьим headless-клиентом: стабильно, полная карта, без окна
        println!("запуск: арбитр RefBot (headless)");
        if let Err(err) = spawn_bwheadless(cfg, false, "RefBot", map, slots, "ref_bot.log", "Terran") {
            eprintln!("не удалось запустить арбитра: {err}");
            kill_leftovers();
            return 1;
        }
        sleep(Duration::from_secs(8));
        let ref_start = cfg.results().join("ref_start.txt");
        let wait_until = Instant::now() + Duration::from_secs(60);
        while Instant::now() < wait_until && !ref_start.exists() {
            sleep(Duration::from_secs(3));
        }
        if ref_start.exists() {
            println!("арбитр в игре, полная карта включена");
        } else {
            println!("арбитр не вошёл");
        }
        return finish_referee(cfg, map, timeout_min, started, &report_path);
    }

    // Оконный арбитр через Chaoslauncher: Start и лобби ведёт arena-win.
    let launcher = launcher_path();
    println!("запуск: арбитр в окне (Chaoslauncher)");
    if let Err(err) = Command::new(&launcher).current_dir(launcher.parent().unwrap_or(Path::new("."))).spawn() {
        eprintln!("не удалось запустить лаунчер: {err}");
        kill_leftovers();
        return 1;
    }
    sleep(Duration::from_secs(3));

    let mut window = false;
    for _ in 0..3 {
        let _ = run_helper(&["launcher-start"]);
        let wait_until = Instant::now() + Duration::from_secs(50);
        while Instant::now() < wait_until {
            sleep(Duration::from_secs(2));
            if game_window_alive() {
                window = true;
                break;
            }
        }
        if window {
            break;
        }
    }
    if !window {
        eprintln!("окно игры не появилось");
        kill_leftovers();
        return 1;
    }
    println!("окно игры появилось");
    sleep(Duration::from_secs(12));

    // Проверенный путь по лобби
    println!("веду арбитра в лобби");
    let steps: &[(i32, i32, &str)] = &[
        (150, 232, "Multiplayer"),
        (385, 268, "Brood War Expansion"),
        (105, 171, "Local PC"),
        (520, 396, "OK провайдера"),
        (520, 396, "OK профиля"),
        (70, 101, "выбор игры"),
        (520, 396, "OK вход"),
    ];
    for (x, y, label) in steps {
        if !click_game(*x, *y) {
            println!("шаг пропущен: {label}");
        }
        sleep(Duration::from_millis(1500));
    }

    let ref_start = cfg.results().join("ref_start.txt");
    let wait_until = Instant::now() + Duration::from_secs(60);
    while Instant::now() < wait_until && !ref_start.exists() {
        sleep(Duration::from_secs(3));
    }
    if ref_start.exists() {
        println!("арбитр в игре, полная карта включена");
    } else {
        println!("арбитр не вошёл — смотрю, что вышло");
    }

    return finish_referee(cfg, map, timeout_min, started, &report_path);
}

fn finish_referee(cfg: &Config, map: &str, timeout_min: u64, started: Instant, report_path: &Path) -> i32 {
    let deadline = started + Duration::from_secs(timeout_min * 60);
    let mut outcome = "timeout";
    let mut verdict = String::from("не определён");
    while Instant::now() < deadline {
        sleep(Duration::from_secs(5));
        if count_starcraft() == 0 {
            outcome = "finished";
            break;
        }
        let arena_buildings = read_key(&cfg.results().join("status_arena.txt"), "buildings");
        let rush_buildings = read_key(&cfg.results().join("status_rush.txt"), "buildings");
        if arena_buildings == Some(0) {
            verdict = "побеждает RushBot (у ArenaBot не осталось зданий)".into();
            outcome = "finished";
            break;
        }
        if rush_buildings == Some(0) {
            verdict = "побеждает ArenaBot (у RushBot не осталось зданий)".into();
            outcome = "finished";
            break;
        }
    }
    let duration = started.elapsed().as_secs();
    if outcome == "timeout" {
        let arena_buildings = read_key(&cfg.results().join("status_arena.txt"), "buildings").unwrap_or(-1);
        let rush_buildings = read_key(&cfg.results().join("status_rush.txt"), "buildings").unwrap_or(-1);
        verdict = if arena_buildings > rush_buildings {
            "ArenaBot по зданиям (таймаут)".to_string()
        } else if rush_buildings > arena_buildings {
            "RushBot по зданиям (таймаут)".to_string()
        } else {
            "ничья (таймаут)".to_string()
        };
    }

    let mut text = String::new();
    text.push_str(&format!("# Живой матч с арбитром\n\n- карта: {map}\n"));
    text.push_str(&format!("- длительность: {duration} с\n"));
    text.push_str(&format!("- итог: {outcome}\n"));
    text.push_str(&format!("- победитель: {verdict}\n"));
    if let Ok(protocol) = fs::read_to_string(cfg.results().join("ref_state.txt")) {
        text.push_str("\nПротокол арбитра:\n\n```\n");
        text.push_str(&protocol);
        text.push_str("```\n");
    }
    let _ = fs::write(&report_path, text);

    println!("длительность: {duration} с");
    println!("итог: {outcome}");
    println!("победитель: {verdict}");
    println!("отчёт: {}", report_path.display());
    kill_leftovers();
    0
}

fn write_ini_human(cfg: &Config, map: &str, bots: &[String]) -> std::io::Result<()> {
    let path = cfg.ini();
    let text = fs::read_to_string(&path)?;
    let mut out = String::new();
    for line in text.lines() {
        let trimmed = line.trim_start();
        if trimmed.starts_with("auto_menu") {
            out.push_str("auto_menu = OFF\n");
        } else if trimmed.starts_with("drop_players") {
            out.push_str("drop_players = OFF\n");
        } else if trimmed.starts_with("map ") || trimmed.starts_with("map=") {
            out.push_str(&format!("map = {map}\n"));
        } else if trimmed.starts_with("ai ") || trimmed.starts_with("ai=") {
            out.push_str(&format!("ai     = {}\n", bots.join(", ")));
        } else {
            out.push_str(line);
            out.push('\n');
        }
    }
    fs::write(path, out)
}

/// Режим «играю сам»: оконный клиент для человека + бот-соперник, который
/// сам подключается к созданной им игре./// Режим «играю сам»: оконный клиент для человека + бот-соперник, который
/// сам подключается к созданной им игре.
fn cmd_play(cfg: &Config, map: &str, opponent: &str, opponent_race: &str) -> i32 {
    fs::create_dir_all(&cfg.run_dir).ok();
    kill_leftovers();
    sleep(Duration::from_secs(3));
    clean_results(cfg);

    let bots = vec![
        "bwapi-data/AI/IdleBot.dll".to_string(),
        format!("bwapi-data/AI/{opponent}"),
    ];
    if let Err(err) = write_ini_human(cfg, map, &bots) {
        eprintln!("не могу записать bwapi.ini: {err}");
        return 1;
    }

    println!("запуск окна игры...");
    // Оконного клиента поднимаем тем же bwheadless: путь к игре берётся из SC_GAME_DIR,
    // архив остаётся самодостаточным.
    let exe = cfg.game_dir.join("StarCraft.exe");
    let win_args = vec![
        "-e".to_string(),
        exe.display().to_string(),
        "-l".to_string(),
        r"bwapi-data\BWAPI.dll".to_string(),
        "--localpc".to_string(),
        "--installpath".to_string(),
        cfg.game_dir.display().to_string(),
        "--headful".to_string(),
    ];
    let win_log = cfg.run_dir.join("play_window.log");
    let win_out = match fs::File::create(&win_log) {
        Ok(file) => file,
        Err(err) => {
            eprintln!("не могу создать лог окна: {err}");
            return 1;
        }
    };
    if let Err(err) = Command::new(&cfg.bwheadless)
        .args(win_args)
        .current_dir(&cfg.game_dir)
        .stdout(win_out)
        .spawn()
    {
        eprintln!("не удалось открыть окно игры: {err}");
        return 1;
    }

    let mut window = false;
    for _ in 0..30 {
        sleep(Duration::from_secs(2));
        if run_helper(&["find-windows", "--min-width", "400"]) {
            window = true;
            break;
        }
    }
    if !window {
        eprintln!("окно игры не появилось");
        kill_leftovers();
        return 1;
    }
    println!("окно открыто: выбери Multiplayer -> Local Area Network (UDP) -> Create Game");

    println!("запуск соперника ({opponent}): он ждёт игру и подключится сам");
    let args = vec![
        "-e".to_string(),
        exe.display().to_string(),
        "-j".to_string(),
        "-r".to_string(),
        opponent_race.to_string(),
        "-n".to_string(),
        "Opponent".to_string(),
        "-l".to_string(),
        r"bwapi-data\BWAPI.dll".to_string(),
        "--localpc".to_string(),
        "--installpath".to_string(),
        cfg.game_dir.display().to_string(),
    ];
    let log_path = cfg.run_dir.join("play_opponent.log");
    let out = match fs::File::create(&log_path) {
        Ok(file) => file,
        Err(err) => {
            eprintln!("не могу создать лог: {err}");
            return 1;
        }
    };
    let err = out.try_clone().ok();
    let mut command = Command::new(&cfg.bwheadless);
    command.args(args).current_dir(&cfg.game_dir).stdout(out);
    if let Some(err) = err {
        command.stderr(err);
    }
    if let Err(err) = command.spawn() {
        eprintln!("не удалось запустить соперника: {err}");
        return 1;
    }

    println!();
    println!("готово. Создай игру в лобби на карте {map}, соперник зайдёт сам.");
    println!("выход — закрой игру (после этого появится отчёт).");

    let started = Instant::now();
    let limit = started + Duration::from_secs(90 * 60);
    while Instant::now() < limit {
        sleep(Duration::from_secs(5));
        if count_starcraft() == 0 {
            break;
        }
    }
    let duration = started.elapsed().as_secs();

    let results = cfg.results();
    let mut result_files = 0;
    let mut winner: Option<String> = None;
    if let Ok(entries) = fs::read_dir(&results) {
        for entry in entries.flatten() {
            let name = entry.file_name().to_string_lossy().to_string();
            if !name.starts_with("result_") {
                continue;
            }
            result_files += 1;
            let path = entry.path();
            let body = fs::read_to_string(&path).unwrap_or_default();
            if body.lines().any(|l| l.trim() == "winner=1") {
                winner = read_player(&path);
            }
        }
    }

    let report_path = cfg.run_dir.join(format!("play-{}.md", stamp()));
    let mut text = String::new();
    text.push_str("# Матч: человек против бота\n\n");
    text.push_str(&format!("- карта: {map}\n"));
    text.push_str(&format!("- длительность: {duration} с\n"));
    text.push_str(&format!("- файлов результата: {result_files}\n"));
    match &winner {
        Some(name) => text.push_str(&format!("- победитель: {name}\n")),
        None => text.push_str("- победитель: не определён (игра закрыта без результата)\n"),
    }
    let replay = newest_replay(cfg, SystemTime::now() - Duration::from_secs(duration + 300));
    match &replay {
        Some(path) => text.push_str(&format!("- повтор: {}\n", path.display())),
        None => text.push_str("- повтор: не найден\n"),
    }
    let _ = fs::write(&report_path, text);
    println!("длительность: {duration} с");
    println!("отчёт: {}", report_path.display());
    kill_leftovers();
    0
}/// Режим «мой ИИ»: бот-мост против выбранного соперника.
/// Клиент ИИ запускается отдельно (см. docs/PROTOCOL-BRIDGE.md).
fn cmd_ai(cfg: &Config, map: &str, timeout_min: u64, opponent: &str) -> i32 {
    fs::create_dir_all(&cfg.run_dir).ok();
    kill_leftovers();
    sleep(Duration::from_secs(3));
    clean_results(cfg);

    let bots = vec![
        "bwapi-data/AI/BridgeBot.dll".to_string(),
        format!("bwapi-data/AI/{opponent}"),
    ];
    if let Err(err) = write_ini_with(cfg, map, &bots) {
        eprintln!("не могу записать bwapi.ini: {err}");
        return 1;
    }

    println!("режим «мой ИИ»: бот-мост слушает 127.0.0.1:7777");
    println!("запусти своего клиента, например:");
    println!("    python tools/bridge_client.py 7777");
    println!("затем жди: матч начнётся сам и идёт до победы или {timeout_min} минут");
    println!();

    let result = run_match(cfg, map, timeout_min, 2, &bots, ("Terran", "Terran"));
    // В режиме ИИ хост — бот-мост с игровым именем «ArenaBot»; зовём его «мой ИИ»
    let verdict_text = match result.winner.as_deref() {
        Some("ArenaBot") => "побеждает мой ИИ (через мост)".to_string(),
        Some(other) => format!("побеждает {other}"),
        None => verdict(&result),
    };
    println!("итог: {}", result.outcome);
    println!("победитель: {verdict_text}");

    let report_path = cfg.run_dir.join(format!("ai-{}.md", stamp()));
    let mut text = String::new();
    text.push_str("# Матч ИИ через мост\n\n");
    text.push_str(&format!("- карта: {map}\n"));
    text.push_str(&format!("- длительность: {} с\n", result.duration_secs));
    text.push_str(&format!("- итог: {}\n", result.outcome));
    text.push_str(&format!("- победитель: {verdict_text}\n"));
    text.push_str("- протокол: docs/PROTOCOL-BRIDGE.md\n");
    if let Ok(log) = fs::read_to_string(cfg.run_dir.join("bridge_client.log")) {
        text.push_str("\nЛог клиента (хвост):\n\n```\n");
        let tail: Vec<&str> = log.lines().rev().take(20).collect();
        for line in tail.iter().rev() {
            text.push_str(line);
            text.push('\n');
        }
        text.push_str("```\n");
    }
    let _ = fs::write(&report_path, text);
    println!("отчёт: {}", report_path.display());
    kill_leftovers();
    0
}
/// Остановить всё: игры, мосты, лаунчеры.
fn cmd_stop() -> i32 {
    let before = count_starcraft();
    kill_leftovers();
    sleep(Duration::from_secs(1));
    let after = count_starcraft();
    println!("остановлено: было процессов игры {before}, осталось {after}");
    if after == 0 { 0 } else { 1 }
}
fn cmd_host(cfg: &Config, map: &str, slots: usize) -> i32 {
    fs::create_dir_all(&cfg.run_dir).ok();
    if let Err(err) = write_ini(cfg, map) {
        eprintln!("не могу записать bwapi.ini: {err}");
        return 1;
    }
    match spawn_bwheadless(cfg, true, "ArenaBot", map, slots, "arena_host.log", "Terran") {
        Ok(_) => {
            println!(
                "хост запущен: карта {map}, слотов {slots}, лог: {}/arena_host.log",
                cfg.run_dir.display()
            );
            0
        }
        Err(err) => {
            eprintln!("не удалось запустить: {err}");
            1
        }
    }
}

fn write_ini_bnet(cfg: &Config, name: &str, ai: &str) -> std::io::Result<()> {
    let path = cfg.ini();
    let text = fs::read_to_string(&path)?;
    let mut out = String::new();
    for line in text.lines() {
        let trimmed = line.trim_start();
        if trimmed.starts_with("auto_menu") {
            out.push_str("auto_menu = BATTLE_NET\n");
        } else if trimmed.starts_with("character_name") {
            out.push_str(&format!("character_name = {name}\n"));
        } else if trimmed.starts_with("ai ") || trimmed.starts_with("ai=") {
            out.push_str(&format!("ai     = {ai}\n"));
        } else {
            out.push_str(line);
            out.push('\n');
        }
    }
    fs::write(path, out)
}

fn write_ini_demo(
    cfg: &Config,
    map: &str,
    bots: &[String],
    races: &[String],
    name: &str,
) -> std::io::Result<()> {
    let path = cfg.ini();
    let text = fs::read_to_string(&path)?;
    let mut out = String::new();
    let mut section = String::new();
    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.starts_with('[') && trimmed.ends_with(']') {
            section = trimmed.trim_matches(&['[', ']'][..]).to_lowercase();
            out.push_str(line);
            out.push('\n');
            continue;
        }
        let key = trimmed.split('=').next().unwrap_or("").trim().to_lowercase();
        let replacement = if section == "ai" && key == "ai" {
            Some(format!("ai = {}", bots.join(", ")))
        } else if section == "auto_menu" && key == "auto_menu" {
            Some("auto_menu = LAN".to_string())
        } else if section == "auto_menu" && key == "character_name" {
            Some(format!("character_name = {name}"))
        } else if section == "auto_menu" && key == "race" {
            Some(format!("race = {}", races.join(", ")))
        } else if section == "auto_menu" && key == "map" {
            Some(format!("map = {map}"))
        } else if section == "auto_menu" && key == "game" {
            Some("game = JOIN_FIRST".to_string())
        } else if section == "auto_menu" && key == "auto_restart" {
            Some("auto_restart = ON".to_string())
        } else if section == "auto_menu" && key == "wait_for_min_players" {
            Some("wait_for_min_players = 2".to_string())
        } else {
            None
        };
        match replacement {
            Some(text_line) => {
                out.push_str(&text_line);
                out.push('\n');
            }
            None => {
                out.push_str(line);
                out.push('\n');
            }
        }
    }
    fs::write(path, out)
}

/// Демо: два окна, в каждом свой бот. Окна раскладываются рядом.
fn cmd_demo(
    cfg: &Config,
    map: &str,
    bots: (&str, &str),
    races: (&str, &str),
    names: (&str, &str),
    timeout_min: u64,
) -> i32 {
    fs::create_dir_all(&cfg.run_dir).ok();
    kill_leftovers();
    sleep(Duration::from_secs(3));
    clean_results(cfg);

    let bot_list = vec![
        if bots.0.starts_with("bwapi-data/AI/") {
            bots.0.to_string()
        } else {
            format!("bwapi-data/AI/{}", bots.0)
        },
        if bots.1.starts_with("bwapi-data/AI/") {
            bots.1.to_string()
        } else {
            format!("bwapi-data/AI/{}", bots.1)
        },
    ];
    let race_list = vec![races.0.to_string(), races.1.to_string()];

    if let Err(err) = write_ini_demo(cfg, map, &bot_list, &race_list, names.0) {
        eprintln!("не могу записать bwapi.ini: {err}");
        return 1;
    }

    let launcher = launcher_path();
    if !launcher.exists() {
        eprintln!("не найден лаунчер: {}", launcher.display());
        return 1;
    }
    let _ = Command::new(&launcher)
        .current_dir(launcher.parent().unwrap_or(Path::new(".")))
        .spawn();
    sleep(Duration::from_secs(4));

    println!("окно 1: {} ({})", names.0, races.0);
    let _ = run_helper(&["launcher-start"]);
    for _ in 0..8 {
        sleep(Duration::from_secs(3));
        let _ = run_helper(&["tile"]);
    }

    if let Err(err) = write_ini_demo(cfg, map, &bot_list, &race_list, names.1) {
        eprintln!("не могу обновить bwapi.ini: {err}");
        return 1;
    }
    println!("окно 2: {} ({})", names.1, races.1);
    let _ = run_helper(&["launcher-start"]);
    for _ in 0..10 {
        sleep(Duration::from_secs(3));
        let _ = run_helper(&["tile"]);
    }
    println!("окна разложены рядом");

    let started = SystemTime::now();
    let limit = Duration::from_secs(timeout_min.saturating_mul(60));
    let mut winner: Option<String> = None;
    while started.elapsed().unwrap_or_default() < limit {
        sleep(Duration::from_secs(5));
        if let Ok(entries) = fs::read_dir(cfg.results()) {
            for entry in entries.flatten() {
                let name = entry.file_name().to_string_lossy().to_string();
                if !name.starts_with("result_") {
                    continue;
                }
                let body = fs::read_to_string(entry.path()).unwrap_or_default();
                if body.lines().any(|line| line.trim() == "winner=1") {
                    winner = read_player(&entry.path());
                }
            }
        }
        if winner.is_some() {
            break;
        }
    }

    let duration = started.elapsed().unwrap_or_default().as_secs();
    match &winner {
        Some(name) => println!("победитель: {name} ({duration} с)"),
        None => println!("победитель: не определён за {timeout_min} мин"),
    }

    let report_path = cfg.run_dir.join(format!("demo-{}.md", stamp()));
    let mut text = String::new();
    text.push_str("# Демо: два бота в окнах\n\n");
    text.push_str(&format!("- карта: {map}\n"));
    text.push_str(&format!("- окно 1: {} ({})\n", names.0, races.0));
    text.push_str(&format!("- окно 2: {} ({})\n", names.1, races.1));
    text.push_str(&format!("- длительность: {duration} с\n"));
    match &winner {
        Some(name) => text.push_str(&format!("- победитель: {name}\n")),
        None => text.push_str("- победитель: не определён\n"),
    }
    if let Some(path) = newest_replay(cfg, SystemTime::now() - Duration::from_secs(duration + 300)) {
        text.push_str(&format!("- повтор: {}\n", path.display()));
    }
    let _ = fs::write(&report_path, text);
    println!("отчёт: {}", report_path.display());
    if std::env::var("SC_KEEP").is_err() {
        kill_leftovers();
    } else {
        println!("клиенты оставлены: серия продолжится сама");
    }
    0
}

fn write_ini_ffa(
    cfg: &Config,
    map: &str,
    bots: &[String],
    races: &[String],
    name: &str,
    players: usize,
) -> std::io::Result<()> {
    let path = cfg.ini();
    let text = fs::read_to_string(&path)?;
    let mut out = String::new();
    let mut section = String::new();
    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.starts_with('[') && trimmed.ends_with(']') {
            section = trimmed.trim_matches(&['[', ']'][..]).to_lowercase();
            out.push_str(line);
            out.push('\n');
            continue;
        }
        let key = trimmed.split('=').next().unwrap_or("").trim().to_lowercase();
        let replacement = if section == "ai" && key == "ai" {
            Some(format!("ai = {}", bots.join(", ")))
        } else if section == "auto_menu" && key == "auto_menu" {
            Some("auto_menu = LAN".to_string())
        } else if section == "auto_menu" && key == "character_name" {
            Some(format!("character_name = {name}"))
        } else if section == "auto_menu" && key == "race" {
            Some(format!("race = {}", races.join(", ")))
        } else if section == "auto_menu" && key == "map" {
            Some(format!("map = {map}"))
        } else if section == "auto_menu" && key == "game" {
            Some("game = JOIN_FIRST".to_string())
        } else if section == "auto_menu" && key == "auto_restart" {
            Some("auto_restart = ON".to_string())
        } else if section == "auto_menu" && key == "wait_for_min_players" {
            Some(format!("wait_for_min_players = {players}"))
        } else {
            None
        };
        match replacement {
            Some(text_line) => {
                out.push_str(&text_line);
                out.push('\n');
            }
            None => {
                out.push_str(line);
                out.push('\n');
            }
        }
    }
    fs::write(path, out)
}

/// Рубилово: несколько ботов, каждый сам за себя.
fn cmd_ffa(cfg: &Config, map: &str, timeout_min: u64, windows: usize, referee: bool, bot_count: usize) -> i32 {
    fs::create_dir_all(&cfg.run_dir).ok();
    kill_leftovers();
    sleep(Duration::from_secs(3));
    clean_results(cfg);

    let mut bots: Vec<String> = ["ZergBot.dll", "ProtossBot.dll", "ArenaBot.dll", "RushBot.dll"]
        .iter()
        .map(|name| format!("bwapi-data/AI/{name}"))
        .collect();
    let mut races: Vec<String> = ["Zerg", "Protoss", "Terran", "Terran"]
        .iter()
        .map(|race| race.to_string())
        .collect();
    let keep = bot_count.clamp(1, bots.len());
    bots.truncate(keep);
    races.truncate(keep);
    if referee {
        // Арбитр — пятый игрок: видит всю карту и водит камеру за боем
        bots.push("bwapi-data/AI/RefBot.dll".to_string());
        races.push("Terran".to_string());
    }
    let players = bots.len();
    let windows = windows.min(players);

    if let Err(err) = write_ini_ffa(cfg, map, &bots, &races, "arena", players) {
        eprintln!("не могу записать bwapi.ini: {err}");
        return 1;
    }

    let launcher = launcher_path();
    if !launcher.exists() {
        eprintln!("не найден лаунчер: {}", launcher.display());
        return 1;
    }
    let _ = Command::new(&launcher)
        .current_dir(launcher.parent().unwrap_or(Path::new(".")))
        .spawn();
    sleep(Duration::from_secs(4));

    println!("рубилово на {map}: {players} ботов, каждый сам за себя, окон {windows}");

    if windows == 0 {
        // Без окон: хост поднимаем headless, гостей добираем подключением
        if let Err(err) = spawn_bwheadless(cfg, true, "arena", map, players, "ffa_host.log", &races[0]) {
            eprintln!("не удалось поднять хоста: {err}");
            return 1;
        }
        sleep(Duration::from_secs(8));
        for slot in 1..players {
            let name = format!("Bot{}", slot + 1);
            println!("без окна: {name} ({})", races[slot]);
            let args = vec![
                "-e".to_string(),
                cfg.game_dir.join("StarCraft.exe").display().to_string(),
                "-j".to_string(),
                "-r".to_string(),
                races[slot].clone(),
                "-n".to_string(),
                name,
                "-l".to_string(),
                r"bwapi-data\BWAPI.dll".to_string(),
                "--localpc".to_string(),
                "--installpath".to_string(),
                cfg.game_dir.display().to_string(),
            ];
            let log_path = cfg.run_dir.join(format!("ffa_slot{}.log", slot + 1));
            if let Ok(out) = fs::File::create(&log_path) {
                let err_file = out.try_clone().ok();
                let mut command = Command::new(&cfg.bwheadless);
                command.args(&args).current_dir(&cfg.game_dir).stdout(out);
                if let Some(err_file) = err_file {
                    command.stderr(err_file);
                }
                let _ = command.spawn();
            }
            sleep(Duration::from_secs(6));
        }
        let started = SystemTime::now();
        let limit = Duration::from_secs(timeout_min.saturating_mul(60));
        let mut winner: Option<String> = None;
        while started.elapsed().unwrap_or_default() < limit {
            sleep(Duration::from_secs(5));
            if let Ok(entries) = fs::read_dir(cfg.results()) {
                for entry in entries.flatten() {
                    let name = entry.file_name().to_string_lossy().to_string();
                    if !name.starts_with("result_") {
                        continue;
                    }
                    let body = fs::read_to_string(entry.path()).unwrap_or_default();
                    if body.lines().any(|line| line.trim() == "winner=1") {
                        winner = read_player(&entry.path());
                    }
                }
            }
            if winner.is_some() {
                break;
            }
        }
        let duration = started.elapsed().unwrap_or_default().as_secs();
        match &winner {
            Some(name) => println!("победитель рубилова: {name} ({duration} с)"),
            None => println!("победитель: не определён за {timeout_min} мин"),
        }
        let report_path = cfg.run_dir.join(format!("ffa-{}.md", stamp()));
        let mut text = String::new();
        text.push_str("# Рубилово (без окон)\n\n");
        text.push_str(&format!("- карта: {map}\n"));
        text.push_str("- формат: каждый сам за себя\n");
        for (index, bot) in bots.iter().enumerate() {
            text.push_str(&format!("- слот {}: {} ({})\n", index + 1, bot, races[index]));
        }
        text.push_str(&format!("- длительность: {duration} с\n"));
        match &winner {
            Some(name) => text.push_str(&format!("- победитель: {name}\n")),
            None => text.push_str("- победитель: не определён\n"),
        }
        if let Some(path) = newest_replay(cfg, SystemTime::now() - Duration::from_secs(duration + 300)) {
            text.push_str(&format!("- повтор: {}\n", path.display()));
        }
        let _ = fs::write(&report_path, text);
        println!("отчёт: {}", report_path.display());
        kill_leftovers();
        return 0;
    }

    let profiles = ["arena", "a2", "a3", "a4", "a5"];
    for (index, profile) in profiles.iter().enumerate().take(windows) {
        if index > 0 {
            if let Err(err) = write_ini_ffa(cfg, map, &bots, &races, profile, players) {
                eprintln!("не могу обновить bwapi.ini: {err}");
                return 1;
            }
        }
        println!("окно {}: {} ({})", index + 1, profile, races[index]);
        let before = count_starcraft();
        let _ = run_helper(&["launcher-start"]);
        // Ждём старт процесса StarCraft (не всё окно), затем даём BWAPI дочитать ini
        let wait_start = Instant::now();
        while wait_start.elapsed() < Duration::from_secs(30) {
            sleep(Duration::from_millis(300));
            if count_starcraft() > before {
                break;
            }
        }
        sleep(Duration::from_millis(1800));
    }
    // Дожидаемся, пока все окна появятся, и раскладываем сеткой
    let all_start = Instant::now();
    while all_start.elapsed() < Duration::from_secs(120) && count_game_windows() < windows {
        sleep(Duration::from_millis(500));
    }
    let _ = run_helper(&["tile"]);
    // Окна могут доехать после первого раскладывания — повторяем
    sleep(Duration::from_secs(4));
    let _ = run_helper(&["tile"]);

    // Остальные заходят без окон, чтобы не городить восемь окон на экране
    for (index, name) in ["Bot3", "Bot4"].iter().enumerate() {
        if windows + index >= players {
            break;
        }
        let slot = windows + index;
        let race = races[slot].clone();
        println!("без окна: {name} ({race})");
        let args = vec![
            "-e".to_string(),
            cfg.game_dir.join("StarCraft.exe").display().to_string(),
            "-j".to_string(),
            "-r".to_string(),
            race,
            "-n".to_string(),
            name.to_string(),
            "-l".to_string(),
            r"bwapi-data\BWAPI.dll".to_string(),
            "--localpc".to_string(),
            "--installpath".to_string(),
            cfg.game_dir.display().to_string(),
        ];
        let log_path = cfg.run_dir.join(format!("ffa_{name}.log"));
        if let Ok(out) = fs::File::create(&log_path) {
            let err_file = out.try_clone().ok();
            let mut command = Command::new(&cfg.bwheadless);
            command.args(&args).current_dir(&cfg.game_dir).stdout(out);
            if let Some(err_file) = err_file {
                command.stderr(err_file);
            }
            let _ = command.spawn();
        }
        sleep(Duration::from_secs(10));
    }

    let started = SystemTime::now();
    let limit = Duration::from_secs(timeout_min.saturating_mul(60));
    let mut winner: Option<String> = None;
    while started.elapsed().unwrap_or_default() < limit {
        sleep(Duration::from_secs(5));
        if let Ok(entries) = fs::read_dir(cfg.results()) {
            for entry in entries.flatten() {
                let name = entry.file_name().to_string_lossy().to_string();
                if !name.starts_with("result_") {
                    continue;
                }
                let body = fs::read_to_string(entry.path()).unwrap_or_default();
                if body.lines().any(|line| line.trim() == "winner=1") {
                    winner = read_player(&entry.path());
                }
            }
        }
        if winner.is_some() {
            break;
        }
    }

    let duration = started.elapsed().unwrap_or_default().as_secs();
    match &winner {
        Some(name) => println!("победитель рубилова: {name} ({duration} с)"),
        None => println!("победитель: не определён за {timeout_min} мин"),
    }

    let report_path = cfg.run_dir.join(format!("ffa-{}.md", stamp()));
    let mut text = String::new();
    text.push_str("# Рубилово: боты сами за себя\n\n");
    text.push_str(&format!("- карта: {map}\n"));
    text.push_str("- формат: каждый сам за себя\n");
    for (index, bot) in bots.iter().enumerate() {
        text.push_str(&format!("- слот {}: {} ({})\n", index + 1, bot, races[index]));
    }
    text.push_str(&format!("- длительность: {duration} с\n"));
    match &winner {
        Some(name) => text.push_str(&format!("- победитель: {name}\n")),
        None => text.push_str("- победитель: не определён\n"),
    }
    if let Some(path) = newest_replay(cfg, SystemTime::now() - Duration::from_secs(duration + 300)) {
        text.push_str(&format!("- повтор: {}\n", path.display()));
    }
    let _ = fs::write(&report_path, text);
    println!("отчёт: {}", report_path.display());
    if std::env::var("SC_KEEP").is_err() {
        kill_leftovers();
    }
    0
}

/// Открыть повтор в окне игры.
fn cmd_replay(cfg: &Config, file: &str) -> i32 {
    kill_leftovers();
    sleep(Duration::from_secs(3));

    let replay = if file.is_empty() {
        newest_replay(cfg, SystemTime::now() - Duration::from_secs(86400))
    } else {
        Some(PathBuf::from(file))
    };
    let Some(replay) = replay else {
        eprintln!("повтор не найден");
        return 1;
    };
    let relative = replay
        .strip_prefix(&cfg.game_dir)
        .map(|path| path.display().to_string())
        .unwrap_or_else(|_| replay.display().to_string());
    println!("повтор: {}", replay.display());

    let path = cfg.ini();
    let text = match fs::read_to_string(&path) {
        Ok(text) => text,
        Err(err) => {
            eprintln!("не могу прочитать bwapi.ini: {err}");
            return 1;
        }
    };
    let mut out = String::new();
    let mut section = String::new();
    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.starts_with('[') && trimmed.ends_with(']') {
            section = trimmed.trim_matches(&['[', ']'][..]).to_lowercase();
            out.push_str(line);
            out.push('\n');
            continue;
        }
        let key = trimmed.split('=').next().unwrap_or("").trim().to_lowercase();
        let replacement = if section == "auto_menu" && key == "auto_menu" {
            Some("auto_menu = SINGLE_PLAYER".to_string())
        } else if section == "auto_menu" && key == "map" {
            Some(format!("map = {relative}"))
        } else if section == "ai" && key == "ai" {
            Some("ai = ".to_string())
        } else {
            None
        };
        match replacement {
            Some(text_line) => {
                out.push_str(&text_line);
                out.push('\n');
            }
            None => {
                out.push_str(line);
                out.push('\n');
            }
        }
    }
    if let Err(err) = fs::write(&path, out) {
        eprintln!("не могу записать bwapi.ini: {err}");
        return 1;
    }

    let launcher = launcher_path();
    if !launcher.exists() {
        eprintln!("не найден лаунчер: {}", launcher.display());
        return 1;
    }
    let _ = Command::new(&launcher)
        .current_dir(launcher.parent().unwrap_or(Path::new(".")))
        .spawn();
    sleep(Duration::from_secs(4));
    let mut window = false;
    for _ in 0..3 {
        let _ = run_helper(&["launcher-start"]);
        for _ in 0..25 {
            sleep(Duration::from_secs(2));
            if run_helper(&["find-windows", "--min-width", "400"]) {
                window = true;
                break;
            }
        }
        if window {
            break;
        }
    }
    if !window {
        eprintln!("окно не появилось");
        return 1;
    }
    println!("повтор открыт в окне игры");
    0
}

/// Захват картинки окна через ffmpeg: в файл или в RTMP-трансляцию.
fn cmd_cast(
    out_file: &str,
    rtmp: &str,
    seconds: u64,
    fps: u32,
    x: i32,
    y: i32,
    w: i32,
    h: i32,
    title: &str,
    mosaic: bool,
    tiles: usize,
) -> i32 {
    if mosaic {
        // Плитка 2x2: каждое окно снимается отдельно, склеивается xstack
        let mut command = Command::new("ffmpeg");
        command.args(["-hide_banner", "-loglevel", "warning", "-y"]);
        for n in 1..=tiles {
            command.args([
                "-f",
                "gdigrab",
                "-framerate",
                &fps.to_string(),
                "-i",
                &format!("title=Brood War #{n}"),
            ]);
        }
        command.args([
            "-filter_complex",
            &format!(
                "{}xstack=inputs={}:layout={}[v]",
                (0..tiles).map(|n| format!("[{n}:v]")).collect::<String>(),
                tiles,
                match tiles {
                    2 => "0_0|w0_0",
                    3 => "0_0|w0_0|0_h0",
                    5 => "0_0|w0_0|w0+w1_0|0_h0|w0_h0",
                    6 => "0_0|w0_0|w0+w1_0|0_h0|w0_h0|w0+w1_h0",
                    _ => "0_0|w0_0|0_h0|w0_h0",
                },
            ),
            "-map",
            "[v]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
        ]);
        if !out_file.is_empty() && seconds > 0 && rtmp.is_empty() {
            command.args(["-t", &seconds.to_string()]);
        }
        if !rtmp.is_empty() {
            command.args(["-tune", "zerolatency", "-g", "60", "-f", "flv"]);
            command.arg(rtmp);
            println!("плитка в эфир: {rtmp}");
        } else {
            command.arg(out_file);
            println!("плитка 2x2 в файл: {out_file}");
        }
        return match command.status() {
            Ok(status) if status.success() => 0,
            Ok(status) => {
                eprintln!("ffmpeg завершился с кодом {status}");
                1
            }
            Err(err) => {
                eprintln!("не удалось запустить ffmpeg: {err}");
                1
            }
        };
    }
    let mut command = Command::new("ffmpeg");
    command.args([
        "-hide_banner",
        "-loglevel",
        "warning",
        "-y",
        "-f",
        "gdigrab",
        "-framerate",
        &fps.to_string(),
    ]);

    if !title.is_empty() {
        command.args(["-i", &format!("title={title}")]);
    } else {
        command.args([
            "-offset_x",
            &x.to_string(),
            "-offset_y",
            &y.to_string(),
            "-video_size",
            &format!("{w}x{h}"),
            "-i",
            "desktop",
        ]);
    }

    if !out_file.is_empty() && seconds > 0 && rtmp.is_empty() {
        command.args(["-t", &seconds.to_string()]);
    }
    command.args([
        "-vf",
        "pad=ceil(iw/2)*2:ceil(ih/2)*2",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
    ]);
    if !rtmp.is_empty() {
        command.args([
            "-tune",
            "zerolatency",
            "-b:v",
            "2500k",
            "-maxrate",
            "2500k",
            "-bufsize",
            "5000k",
            "-g",
            "60",
            "-f",
            "flv",
        ]);
        command.arg(rtmp);
        println!("трансляция: {rtmp}");
    } else {
        command.arg(out_file);
        println!("запись в файл: {out_file}");
    }
    if !title.is_empty() {
        println!("окно: {title} @ {fps} кадров/с");
    } else {
        println!("область: {x},{y} {w}x{h} @ {fps} кадров/с");
    }
    match command.status() {
        Ok(status) if status.success() => 0,
        Ok(status) => {
            eprintln!("ffmpeg завершился с кодом {status}");
            1
        }
        Err(err) => {
            eprintln!("не удалось запустить ffmpeg: {err}");
            eprintln!("проверь, что ffmpeg установлен и есть в PATH");
            1
        }
    }
}

/// Онлайн через свой Battle.net: настраивает шлюз и открывает окно игры.
fn cmd_bnet(cfg: &Config, host: &str, name: &str, ai: &str) -> i32 {
    kill_leftovers();
    sleep(Duration::from_secs(3));

    let gateway = format!("1001\\001\\0{host}\\01\\0AIBWArena");
    let reg = Command::new("reg")
        .args([
            "add",
            r"HKCU\Software\Battle.net\Configuration",
            "/v",
            "Battle.net Gateways",
            "/t",
            "REG_MULTI_SZ",
            "/d",
            &gateway,
            "/f",
        ])
        .status();
    match reg {
        Ok(status) if status.success() => println!("шлюз настроен: AIBWArena -> {host}"),
        _ => {
            eprintln!("не удалось записать шлюз в реестр");
            return 1;
        }
    }

    if let Err(err) = write_ini_bnet(cfg, name, ai) {
        eprintln!("не могу записать bwapi.ini: {err}");
        return 1;
    }
    if !ai.is_empty() {
        println!("бот: {ai}");
    }

    let launcher = launcher_path();
    if !launcher.exists() {
        eprintln!("не найден лаунчер: {}", launcher.display());
        return 1;
    }
    let _ = Command::new(&launcher)
        .current_dir(launcher.parent().unwrap_or(Path::new(".")))
        .spawn();
    sleep(Duration::from_secs(4));

    let mut window = false;
    for _ in 0..3 {
        let _ = run_helper(&["launcher-start"]);
        for _ in 0..25 {
            sleep(Duration::from_secs(2));
            if game_window_alive() {
                window = true;
                break;
            }
        }
        if window {
            break;
        }
    }
    if !window {
        eprintln!("окно игры не появилось");
        kill_leftovers();
        return 1;
    }

    sleep(Duration::from_secs(8));
    println!();
    println!("игра открыта на сервере {host}");
    println!("имя: {name} — введи пароль и жми Ok");
    0
}

/// Шоу: один окно — арбитр, четыре бота — AI-модули в том же процессе.
/// Арбитр видит карту через общий обзор и водит камеру за боем.
/// Шоу: четыре бота без окон, в окне — только арбитр (RefBot).
/// Арбитр видит карту через общий обзор (setVision) и водит камеру за боем.
/// Шоу: арбитр — окно (хост), четыре бота — без окон.
/// Арбитр видит карту через общий обзор (setVision) и водит камеру за боем.
fn cmd_show(cfg: &Config, map: &str, timeout_min: u64) -> i32 {
    fs::create_dir_all(&cfg.run_dir).ok();
    kill_leftovers();
    sleep(Duration::from_secs(3));
    clean_results(cfg);

    // Первый в списке — AI локального игрока (арбитр), дальше — боты-гости
    let bots: Vec<String> = ["RefBot.dll", "ZergBot.dll", "ProtossBot.dll", "ArenaBot.dll", "RushBot.dll"]
        .iter()
        .map(|name| format!("bwapi-data/AI/{name}"))
        .collect();
    let races: Vec<String> = ["Terran", "Zerg", "Protoss", "Terran", "Terran"]
        .iter()
        .map(|race| race.to_string())
        .collect();
    let players = bots.len();

    if let Err(err) = write_ini_ffa(cfg, map, &bots, &races, "arena", players) {
        eprintln!("не могу записать bwapi.ini: {err}");
        return 1;
    }

    let launcher = launcher_path();
    if !launcher.exists() {
        eprintln!("не найден лаунчер: {}", launcher.display());
        return 1;
    }
    let _ = Command::new(&launcher)
        .current_dir(launcher.parent().unwrap_or(Path::new(".")))
        .spawn();
    sleep(Duration::from_secs(3));
    let _ = run_helper(&["launcher-start"]);
    let mut window = false;
    for _ in 0..40 {
        sleep(Duration::from_secs(2));
        if game_window_alive() {
            window = true;
            break;
        }
    }
    if !window {
        eprintln!("окно арбитра не появилось");
        return 1;
    }
    sleep(Duration::from_secs(8));
    for _ in 0..4 {
        let _ = run_helper(&["tile"]);
        sleep(Duration::from_secs(2));
    }
    println!("арбитр в окне; подключаю четырёх ботов без окон");

    // Гости подключаются к игре, созданной окном-хостом
    for slot in 1..players {
        let name = format!("Bot{}", slot + 1);
        println!("без окна: {name} ({})", races[slot]);
        let args = vec![
            "-e".to_string(),
            cfg.game_dir.join("StarCraft.exe").display().to_string(),
            "-j".to_string(),
            "-r".to_string(),
            races[slot].clone(),
            "-n".to_string(),
            name,
            "-l".to_string(),
            r"bwapi-data\BWAPI.dll".to_string(),
            "--localpc".to_string(),
            "--installpath".to_string(),
            cfg.game_dir.display().to_string(),
        ];
        let log_path = cfg.run_dir.join(format!("show_slot{}.log", slot + 1));
        if let Ok(out) = fs::File::create(&log_path) {
            let err_file = out.try_clone().ok();
            let mut command = Command::new(&cfg.bwheadless);
            command.args(&args).current_dir(&cfg.game_dir).stdout(out);
            if let Some(err_file) = err_file {
                command.stderr(err_file);
            }
            let _ = command.spawn();
        }
        sleep(Duration::from_secs(6));
    }

    let started = SystemTime::now();
    let limit = Duration::from_secs(timeout_min.saturating_mul(60));
    let mut winner: Option<String> = None;
    while started.elapsed().unwrap_or_default() < limit {
        sleep(Duration::from_secs(5));
        if !game_window_alive() {
            break;
        }
        if let Ok(entries) = fs::read_dir(cfg.results()) {
            for entry in entries.flatten() {
                let name = entry.file_name().to_string_lossy().to_string();
                if !name.starts_with("result_") {
                    continue;
                }
                let body = fs::read_to_string(entry.path()).unwrap_or_default();
                if body.lines().any(|line| line.trim() == "winner=1") {
                    winner = read_player(&entry.path());
                }
            }
        }
        if winner.is_some() {
            break;
        }
    }

    let duration = started.elapsed().unwrap_or_default().as_secs();
    match &winner {
        Some(name) => println!("победитель: {name} ({duration} с)"),
        None => println!("победитель: не определён за {timeout_min} мин"),
    }
    let report_path = cfg.run_dir.join(format!("show-{}.md", stamp()));
    let mut text = String::new();
    text.push_str("# Шоу: арбитр в окне, боты без окон\n\n");
    text.push_str(&format!("- карта: {map}\n"));
    text.push_str("- арбитр: RefBot (окно, общий обзор, камера-режиссёр)\n");
    text.push_str("- боты: ZergBot, ProtossBot, ArenaBot, RushBot (без окон)\n");
    text.push_str(&format!("- длительность: {duration} с\n"));
    match &winner {
        Some(name) => text.push_str(&format!("- победитель: {name}\n")),
        None => text.push_str("- победитель: не определён\n"),
    }
    let _ = fs::write(&report_path, text);
    println!("отчёт: {}", report_path.display());
    if std::env::var("SC_KEEP").is_err() {
        kill_leftovers();
    }
    0
}

fn print_help() {
    println!("арена Brood War\n");
    println!("  arena status                     — состояние результатов и процессов");
    println!("  arena match [--timeout N] [--map M] [--slots N]");
    println!("  arena test  [--matches N] [--timeout N] [--slots N]");
    println!("  arena referee [--map M] [--timeout N]");
    println!("  arena play  [--map M] [--ai-a Opponent.dll] [--race-a RACE] — играть самому");
    println!("  arena ai    [--timeout N] [--ai-a Opponent.dll] — мой ИИ через мост");
    println!("  arena bnet  [--host H] [--name N] [--ai BOT.dll] — онлайн через свой Battle.net");
    println!("               --ai BOT.dll — готовый бот в сети (без флага — ручная игра)");
    println!("  arena demo  [--ai-a X --race-a Z --ai-b Y --race-b W] — два бота в окнах");
    println!("  arena ffa   [--windows N] [--ref] — рубилово: боты сами за себя
  arena show               — арбитр в окне, четыре бота без окон");
    println!("  arena replay [--file путь.rep] — открыть повтор в окне");
    println!("  arena cast  [--out файл] [--rtmp url] [--title окно] [--seconds N] — захват ffmpeg");
    println!("  arena stop                       — погасить игру и все процессы");
    println!("  arena host  [--map M] [--slots N]");
    println!("  arena help\n");
    println!("переменные: SC_GAME_DIR, SC_BWHEADLESS, SC_RUN_DIR");
}

fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    let cfg = Config::load();
    if args.is_empty() {
        print_help();
        std::process::exit(0);
    }

    let mut map = pick_map(&cfg, DEFAULT_MAP);
    let mut map_set = false;
    let mut ref_headless = false;
    let mut bots = default_bots();
    let mut race_a = String::from("Terran");
    let mut race_b = String::from("Terran");
    let mut timeout_min = 10u64;
    let mut slots = 2usize;
    let mut matches = 5usize;
    let mut bnet_host = String::from("127.0.0.1");
    let mut bnet_name = String::from("arena");
    let mut bnet_ai = String::new();
    let demo_name_a = String::from("arena");
    let mut demo_name_b = String::from("a2");
    let mut ffa_windows = 4usize;
    let mut cast_out = String::from("cast.mp4");
    let mut cast_rtmp = String::new();
    let mut cast_seconds = 30u64;
    let mut cast_fps = 30u32;
    let mut cast_x = 10i32;
    let mut cast_y = 10i32;
    let mut cast_w = 650i32;
    let mut cast_h = 517i32;
    let mut cast_title = String::from("Brood War");
    let mut replay_file = String::new();
    let mut cast_mosaic = false;
    let mut cast_tiles = 5usize;
    let mut ffa_ref = false;
    let mut ffa_bots = 4usize;

    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--map" if i + 1 < args.len() => {
                map = args[i + 1].clone();
                map_set = true;
                i += 2;
            }
            "--timeout" if i + 1 < args.len() => {
                timeout_min = args[i + 1].parse().unwrap_or(10);
                i += 2;
            }
            "--slots" if i + 1 < args.len() => {
                slots = args[i + 1].parse().unwrap_or(2);
                i += 2;
            }
            "--matches" if i + 1 < args.len() => {
                matches = args[i + 1].parse().unwrap_or(5);
                i += 2;
            }
            "--race-a" if i + 1 < args.len() => {
                race_a = args[i + 1].clone();
                i += 2;
            }
            "--race-b" if i + 1 < args.len() => {
                race_b = args[i + 1].clone();
                i += 2;
            }
            "--ai-a" if i + 1 < args.len() => {
                bots[0] = format!("bwapi-data/AI/{}", args[i + 1]);
                i += 2;
            }
            "--ai-b" if i + 1 < args.len() => {
                bots[1] = format!("bwapi-data/AI/{}", args[i + 1]);
                i += 2;
            }
            "--host" if i + 1 < args.len() => {
                bnet_host = args[i + 1].clone();
                i += 2;
            }
            "--name" if i + 1 < args.len() => {
                bnet_name = args[i + 1].clone();
                i += 2;
            }
            "--ai" if i + 1 < args.len() => {
                let v = args[i + 1].clone();
                bnet_ai = if v.contains('/') || v.contains('\\') {
                    v
                } else {
                    format!("bwapi-data/AI/{v}")
                };
                i += 2;
            }
            "--name2" if i + 1 < args.len() => {
                demo_name_b = args[i + 1].clone();
                i += 2;
            }
            "--windows" if i + 1 < args.len() => {
                ffa_windows = args[i + 1].parse().unwrap_or(4);
                i += 2;
            }
            "--out" if i + 1 < args.len() => {
                cast_out = args[i + 1].clone();
                i += 2;
            }
            "--rtmp" if i + 1 < args.len() => {
                cast_rtmp = args[i + 1].clone();
                i += 2;
            }
            "--seconds" if i + 1 < args.len() => {
                cast_seconds = args[i + 1].parse().unwrap_or(30);
                i += 2;
            }
            "--fps" if i + 1 < args.len() => {
                cast_fps = args[i + 1].parse().unwrap_or(30);
                i += 2;
            }
            "--title" if i + 1 < args.len() => {
                cast_title = args[i + 1].clone();
                i += 2;
            }
            "--x" if i + 1 < args.len() => {
                cast_x = args[i + 1].parse().unwrap_or(10);
                i += 2;
            }
            "--y" if i + 1 < args.len() => {
                cast_y = args[i + 1].parse().unwrap_or(10);
                i += 2;
            }
            "--w" if i + 1 < args.len() => {
                cast_w = args[i + 1].parse().unwrap_or(650);
                i += 2;
            }
            "--h" if i + 1 < args.len() => {
                cast_h = args[i + 1].parse().unwrap_or(517);
                i += 2;
            }
            "--file" if i + 1 < args.len() => {
                replay_file = args[i + 1].clone();
                i += 2;
            }
            "--ref-headless" => {
                ref_headless = true;
                i += 1;
            }
            "--mosaic" => {
                cast_mosaic = true;
                i += 1;
            }
            "--ref" => {
                ffa_ref = true;
                i += 1;
            }
            "--players" if i + 1 < args.len() => {
                ffa_bots = args[i + 1].parse().unwrap_or(4);
                i += 2;
            }
            "--tiles" if i + 1 < args.len() => {
                cast_tiles = args[i + 1].parse().unwrap_or(4);
                i += 2;
            }
            _ => i += 1,
        }
    }

    if args[0] == "referee" && !map_set {
        map = pick_map(&cfg, REFEREE_MAP);
        if slots < 3 {
            slots = 3;
        }
    }

    let code = match args[0].as_str() {
        "status" => cmd_status(&cfg),
        "match" => cmd_match(&cfg, &map, timeout_min, slots, &bots, (race_a.as_str(), race_b.as_str())),
        "test" => cmd_test(&cfg, matches, timeout_min, slots, &bots, (race_a.as_str(), race_b.as_str())),
        "referee" => cmd_referee(&cfg, &map, timeout_min, slots, ref_headless),
        "play" => cmd_play(
            &cfg,
            &map,
            &bots[0].trim_start_matches("bwapi-data/AI/").to_string(),
            race_a.as_str(),
        ),
        "ai" => cmd_ai(
            &cfg,
            &map,
            timeout_min,
            &bots[0].trim_start_matches("bwapi-data/AI/").to_string(),
        ),
        "bnet" => cmd_bnet(&cfg, &bnet_host, &bnet_name, &bnet_ai),
        "demo" => cmd_demo(
            &cfg,
            &map,
            (&bots[0], &bots[1]),
            (race_a.as_str(), race_b.as_str()),
            (demo_name_a.as_str(), demo_name_b.as_str()),
            timeout_min,
        ),
        "ffa" => cmd_ffa(&cfg, &map, timeout_min, ffa_windows, ffa_ref, ffa_bots),
        "show" => cmd_show(&cfg, &map, timeout_min),
        "replay" => cmd_replay(&cfg, &replay_file),
        "cast" => cmd_cast(
            &cast_out,
            &cast_rtmp,
            cast_seconds,
            cast_fps,
            cast_x,
            cast_y,
            cast_w,
            cast_h,
            &cast_title,
            cast_mosaic,
            cast_tiles,
        ),
        "stop" => cmd_stop(),
        "host" => cmd_host(&cfg, &map, slots),
        "help" | "--help" | "-h" => {
            print_help();
            0
        }
        other => {
            eprintln!("неизвестная команда: {other}");
            print_help();
            1
        }
    };
    std::process::exit(code);
}








