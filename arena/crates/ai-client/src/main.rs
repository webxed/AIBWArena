//! Эталонный клиент моста арены (без внешних крепостей и без Python).
//!
//! Подключается к боту-мосту (127.0.0.1:7777), читает состояние, играет
//! простую стратегию: рабочие, казарма, морпехи, атака.
//!
//! Запуск: ai-client.exe [порт]

use std::env;
use std::io::{BufRead, BufReader, Write};
use std::net::{TcpListener, TcpStream};

const WORKER_CAP: usize = 12;
const MARINE_TARGET: usize = 8;
const ATTACK_SQUAD: usize = 6;

#[derive(Default)]
struct Unit {
    kind: String,
    x: i32,
    y: i32,
}

#[derive(Default)]
struct State {
    frame: u64,
    minerals: i32,
    supply_used: i32,
    supply_total: i32,
    map: (i32, i32),
    enemy_start: (i32, i32),
    units: Vec<Unit>,
    enemies: Vec<Unit>,
}

fn number_after(text: &str, key: &str) -> Option<i64> {
    let start = text.find(key)? + key.len();
    let rest = &text[start..];
    let digits: String = rest
        .chars()
        .skip_while(|c| *c == '[')
        .take_while(|c| c.is_ascii_digit() || *c == '-' || *c == ',')
        .collect();
    digits.split(',').next()?.trim().parse().ok()
}

fn pair_after(text: &str, key: &str) -> Option<(i32, i32)> {
    let start = text.find(key)? + key.len();
    let rest = &text[start..];
    let inside_start = rest.find('[')? + 1;
    let inside_end = rest[inside_start..].find(']')? + inside_start;
    let parts: Vec<i32> = rest[inside_start..inside_end]
        .split(',')
        .filter_map(|p| p.trim().parse().ok())
        .collect();
    if parts.len() >= 2 {
        Some((parts[0], parts[1]))
    } else {
        None
    }
}

/// Разбирает массив вида `[[1,"Terran_SCV",100,200],...]`.
fn units_after(text: &str, key: &str) -> Vec<Unit> {
    let mut result = Vec::new();
    let Some(start) = text.find(key) else { return result };
    let rest = &text[start + key.len()..];
    let Some(open) = rest.find('[') else { return result };

    let chars: Vec<char> = rest.chars().collect();
    let mut i = open + 1;
    while i < chars.len() {
        while i < chars.len() && (chars[i] == ',' || chars[i].is_whitespace()) {
            i += 1;
        }
        if i >= chars.len() || chars[i] != '[' {
            break;
        }
        let mut j = i + 1;
        let mut item = String::new();
        while j < chars.len() && chars[j] != ']' {
            item.push(chars[j]);
            j += 1;
        }
        let fields: Vec<&str> = item.split(',').collect();
        if fields.len() >= 4 {
            result.push(Unit {
                kind: fields[1].trim().trim_matches('"').to_string(),
                x: fields[2].trim().parse().unwrap_or(0),
                y: fields[3].trim().parse().unwrap_or(0),
            });
        }
        i = j + 1;
    }
    result
}
fn parse_state(json: &str) -> State {
    State {
        frame: number_after(json, "\"frame\":").unwrap_or(0) as u64,
        minerals: number_after(json, "\"minerals\":").unwrap_or(0) as i32,
        supply_used: pair_after(json, "\"supply\":").map(|p| p.0).unwrap_or(0),
        supply_total: pair_after(json, "\"supply\":").map(|p| p.1).unwrap_or(0),
        map: pair_after(json, "\"map\":").unwrap_or((64, 64)),
        enemy_start: pair_after(json, "\"enemy_start\":").unwrap_or((0, 0)),
        units: units_after(json, "\"units\":"),
        enemies: units_after(json, "\"enemies\":"),
    }
}

fn decide(state: &State, last_build_frame: &mut u64) -> Option<String> {
    let workers = state.units.iter().filter(|u| u.kind == "Terran_SCV").count();
    let marines = state.units.iter().filter(|u| u.kind == "Terran_Marine").count();
    let has_barracks = state.units.iter().any(|u| u.kind == "Terran_Barracks");
    let supply_left = state.supply_total - state.supply_used;

    if !has_barracks && workers >= 4 && state.minerals >= 150 && state.frame > *last_build_frame + 600 {
        *last_build_frame = state.frame;
        return Some("build Barracks".to_string());
    }
    if supply_left <= 1 && state.minerals >= 100 && state.frame > *last_build_frame + 2000 {
        *last_build_frame = state.frame;
        return Some("build SupplyDepot".to_string());
    }
    let saving_for_barracks = !has_barracks && state.minerals < 150;
    if !saving_for_barracks && workers < WORKER_CAP && state.minerals >= 50 && supply_left >= 1 {
        return Some("train SCV".to_string());
    }
    if has_barracks && marines < MARINE_TARGET && state.minerals >= 50 && supply_left >= 1 {
        return Some("train Marine".to_string());
    }
    if marines >= ATTACK_SQUAD {
        let (ex, ey) = state.enemy_start;
        if state.frame % 300 < 30 {
            if let Some(target) = state
                .enemies
                .iter()
                .min_by_key(|e| (e.x - ex) * (e.x - ex) + (e.y - ey) * (e.y - ey))
            {
                return Some(format!("attack {} {}", target.x, target.y));
            }
            if ex > 0 || ey > 0 {
                return Some(format!("attack {} {}", ex, ey));
            }
            let (w, h) = state.map;
            return Some(format!("attack {} {}", w * 16, h * 16));
        }
    }
    None
}

fn listen(port: u16) -> std::io::Result<TcpStream> {
    let listener = TcpListener::bind(("127.0.0.1", port))?;
    println!("мост: слушаю 127.0.0.1:{port}, жду игру");
    let (stream, _) = listener.accept()?;
    Ok(stream)
}

fn main() {
    let port: u16 = env::args()
        .nth(1)
        .and_then(|value| value.parse().ok())
        .unwrap_or(7777);

    let stream = match listen(port) {
        Ok(stream) => stream,
        Err(err) => {
            eprintln!("мост: не удалось открыть порт: {err}");
            std::process::exit(1);
        }
    };
    println!("мост: бот подключился");

    let reader = match stream.try_clone() {
        Ok(clone) => BufReader::new(clone),
        Err(err) => {
            eprintln!("мост: {err}");
            std::process::exit(1);
        }
    };
    let mut writer = stream;
    let mut last_command = String::new();
    let mut last_build_frame: u64 = 0;

    for line in reader.lines() {
        let Ok(line) = line else { break };
        if line.starts_with("hello") {
            println!("мост: рукопожатие");
            continue;
        }
        if line.starts_with("bye") {
            println!("мост: игра закончилась ({line})");
            break;
        }
        if let Some(json) = line.strip_prefix("S ") {
            let state = parse_state(json);
            if state.frame % 600 == 0 {
                let workers = state.units.iter().filter(|u| u.kind == "Terran_SCV").count();
                let marines = state.units.iter().filter(|u| u.kind == "Terran_Marine").count();
                let mut kinds: Vec<String> = state.units.iter().map(|u| u.kind.clone()).collect();
                kinds.sort();
                kinds.dedup();
                println!(
                    "  состояние: кадр {}, минералы {}, лимит {}/{}, рабочих {}, морпехов {}, юнитов {}, база врага {:?}, виды: {:?}",
                    state.frame, state.minerals, state.supply_used, state.supply_total,
                    workers, marines, state.units.len(), state.enemy_start, kinds
                );
            }
            if let Some(command) = decide(&state, &mut last_build_frame) {
                if command != last_command {
                    println!("кадр {}: {}", state.frame, command);
                    last_command = command.clone();
                }
                if writer.write_all(format!("{command}\n").as_bytes()).is_err() {
                    break;
                }
            }
        }
    }
    println!("мост: соединение закрыто");
}










