"""Онлайн-тренер AIBWArena: по результату реального матча просит Strata
подобрать числовые параметры бота и сохраняет их в bwapi-data/results
той копии игры, где играл этот бот.

Запуск: python online_trainer.py train_jobs/job-....json
"""
import json
import os
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(os.environ.get("ARENA_SHOW_DIR") or Path(__file__).resolve().parent)
LOG = ROOT / "training.log"
BASE = os.environ.get("ARENA_LLM_BASE", "http://127.0.0.1:8090/v1")
MODEL = os.environ.get("ARENA_MODEL", "qwen4-35b-a3b-ud-iq4_xs")


def log(text):
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}"
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def ask_model(tb, race, params, job, history):
    cfg = tb.RACES[race]
    keys = ", ".join(cfg["limits"])
    ranges = ", ".join(f"{key} {low}-{high}" for key, (low, high) in cfg["limits"].items())
    system = tb.SYSTEM_TEMPLATE.format(
        race=cfg["race"], keys=keys, meaning=cfg["meaning"], ranges=ranges,
    )
    prompt = (
        f"Параметры бота: {json.dumps(params)}\n"
        f"Победитель: {job.get('winner', 'не определён')}. Длительность: {job.get('duration', 0)} с.\n"
        f"Что осталось у бота в конце: рабочих {job.get('workers', 0)}, "
        f"армии {job.get('army', 0)}, зданий {job.get('buildings', 0)}.\n"
        f"Предыдущие попытки: {json.dumps(history[-3:], ensure_ascii=False) if history else 'нет'}.\n"
        "Предложи новые параметры одним JSON."
    )
    payload = {
        "model": MODEL,
        "stream": False,
        "temperature": 0.3,
        "max_tokens": 800,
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
    with urllib.request.urlopen(req, timeout=240) as response:
        body = json.loads(response.read().decode("utf-8"))
    message = body.get("choices", [{}])[0].get("message", {})
    return (message.get("content") or message.get("reasoning_content") or "").strip()


def main():
    job_path = Path(sys.argv[1])
    job = json.loads(job_path.read_text(encoding="utf-8"))
    race = job["race"]
    # train_bot.py читает RESULTS из окружения при импорте
    os.environ["SC_RESULTS_DIR"] = str(job["results_dir"])
    tools_dir = job.get("tools_dir") or os.environ.get("ARENA_TOOLS_DIR") or str(Path(__file__).resolve().parent.parent)
    sys.path.insert(0, tools_dir)
    import train_bot as tb

    if race not in tb.RACES:
        log(f"раса {race} не поддерживается тренером — пропуск")
        return 0
    params = tb.load_params(race)
    hist_path = Path(job.get("history_file", str(ROOT / f"train_history_{race}.json")))
    history = []
    if hist_path.exists():
        try:
            history = json.loads(hist_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            history = []

    label = job.get("label", race)
    log(f"матч {job.get('round')}: {label} ({race}); параметры до: {json.dumps(params)}")
    started = time.time()
    try:
        answer = ask_model(tb, race, params, job, history)
    except Exception as error:  # noqa: BLE001
        log(f"ошибка модели: {error}")
        return 1
    proposed = tb.parse_json(answer, tb.RACES[race]["limits"])
    if not proposed:
        log(f"модель ответила без JSON: {answer[:160]!r}")
        return 0
    new_params = tb.clamp(race, {**params, **proposed})
    tb.save_params(race, new_params)
    history.append({
        "round": job.get("round"), "params": params, "winner": job.get("winner"),
        "next": new_params, "spent_s": round(time.time() - started, 1),
    })
    history = history[-30:]
    try:
        hist_path.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as error:
        log(f"не удалось записать историю: {error}")
    log(f"матч {job.get('round')}: {label} новые параметры: {json.dumps(new_params)}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        log(f"критическая ошибка тренера: {exc!r}")
        sys.exit(1)
