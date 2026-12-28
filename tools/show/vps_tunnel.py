"""Обратный SSH-туннель с нашего VPS к локальному веб-серверу AIBWArena.

    python tools/show/vps_tunnel.py --config L:\\aibwarena-show\\show.local.json

На VPS поднимается слушатель 127.0.0.1:<remote_port> (nginx проксирует на него
публичный порт, например http://185.255.132.239:8080/). При обрыве туннель
переподключается автоматически. Остановка — файл <show_dir>/STOP_TUNNEL.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    args = parser.parse_args()
    config_path = Path(args.config).resolve() if args.config else default_config()
    cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
    root = Path(cfg.get("show_dir", config_path.parent)).resolve()
    log_path = root / "vps_tunnel.log"
    status_path = root / "vps_tunnel.json"

    def log(text):
        line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}"
        print(line, flush=True)
        try:
            with open(log_path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass

    host = str(cfg.get("vps_host") or "185.255.132.239")
    user = str(cfg.get("vps_user") or "root")
    remote_port = int(cfg.get("vps_remote_port") or 18791)
    local_port = int(cfg.get("http_port") or 8791)
    ssh = cfg.get("ssh") or shutil.which("ssh") or r"C:\Windows\System32\OpenSSH\ssh.exe"
    stop_file = root / "STOP_TUNNEL"
    log(f"vps_tunnel старт: {host} 127.0.0.1:{remote_port} -> 127.0.0.1:{local_port}, ssh={ssh}")
    while True:
        if stop_file.exists():
            log("найден STOP_TUNNEL — туннель остановлен")
            break
        status = {
            "pid": os.getpid(),
            "remote": f"{host}:{remote_port}",
            "local": f"127.0.0.1:{local_port}",
            "state": "connecting",
            "since": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        try:
            status_path.write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        command = [
            ssh, "-N",
            "-o", "BatchMode=yes",
            "-o", "ExitOnForwardFailure=yes",
            "-o", "ServerAliveInterval=15",
            "-o", "ServerAliveCountMax=3",
            "-o", "StrictHostKeyChecking=accept-new",
            "-R", f"127.0.0.1:{remote_port}:127.0.0.1:{local_port}",
            f"{user}@{host}",
        ]
        log("ssh " + " ".join(command[1:]))
        try:
            proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        except OSError as error:
            log(f"не удалось запустить ssh: {error!r}")
            time.sleep(10)
            continue
        status["state"] = "running"
        try:
            status_path.write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        while proc.poll() is None:
            if stop_file.exists():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                break
            time.sleep(2)
        code = proc.poll()
        log(f"ssh туннель завершился (код {code}) — переподключаюсь через 5 с")
        if stop_file.exists():
            log("найден STOP_TUNNEL — туннель остановлен")
            break
        time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
