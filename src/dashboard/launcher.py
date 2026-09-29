"""Start/reuse only this local server. Never kill an unrelated port owner."""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen
import webbrowser

import psutil

from src.dashboard.common import ROOT, load_config, read_json, save_json, utc_now
from src.dashboard.jobs import file_lock, process_matches


def healthy(port: int) -> bool:
    try:
        with urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=2) as response:
            return response.status == 200 and response.read().strip() == b"ok"
    except Exception:
        return False


def free_port(preferred: int) -> int:
    for port in range(preferred, preferred + 10):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"포트 {preferred}–{preferred+9} 사용 중입니다. 다른 프로그램을 종료하지 않았습니다.")


def launch(config: dict, *, open_browser=True) -> str:
    cache = config["cache_root"]
    if config.get("mode") == "viewer" and not (cache / "sharing_manifest.json").exists():
        raise RuntimeError("공유 ZIP을 먼저 scripts/share_dashboard.py import로 가져오세요.")
    app = ROOT / "dashboard/app.py"
    with file_lock(cache / "server_launch.lock"):
        state = read_json(cache / "server.json", {})
        if process_matches(state, str(app)):
            if not healthy(state["port"]):
                raise RuntimeError("기존 대시보드 서버가 응답하지 않습니다. 로그 확인 후 --stop으로 종료할 수 있습니다.")
            url = f"http://127.0.0.1:{state['port']}"
        else:
            port = free_port(int(config["port"]))
            log_path = cache / "logs/server.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            # pythonw has no console; the child receives explicit log handles.
            python = ROOT / ".venv/Scripts/python.exe" if os.name == "nt" else Path(sys.executable)
            command = [str(python), "-m", "streamlit", "run", str(app),
                "--server.address", "127.0.0.1", "--server.port", str(port), "--server.headless", "true"]
            child_env = {**os.environ, "PYTHONIOENCODING": "utf-8",
                         "CME_DASHBOARD_MODE": config.get("mode", "operator")}
            if config.get("mode") == "viewer":
                child_env["CME_DASHBOARD_VIEWER_CACHE"] = str(cache)
                for name in ("EODHD_API_KEY", "FRED_API_KEY", "EIA_API_KEY"):
                    child_env.pop(name, None)
            with log_path.open("a", encoding="utf-8") as log:
                proc = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                    env=child_env)
            save_json({"pid": proc.pid, "process_created": psutil.Process(proc.pid).create_time(),
                "port": port, "started_at": utc_now(), "app": str(app)}, cache / "server.json")
            for _ in range(80):
                if healthy(port):
                    break
                if proc.poll() is not None:
                    raise RuntimeError(f"서버 시작 실패. 로그: {log_path}")
                time.sleep(0.5)
            else:
                raise RuntimeError(f"서버 준비 시간 초과. 로그: {log_path}")
            url = f"http://127.0.0.1:{port}"
    if open_browser:
        webbrowser.open(url)
    return url


def stop(config: dict):
    with file_lock(config["cache_root"] / "server_launch.lock"):
        state = read_json(config["cache_root"] / "server.json", {})
        if process_matches(state, str(ROOT / "dashboard/app.py")):
            proc = psutil.Process(state["pid"])
            proc.terminate()
            proc.wait(timeout=10)
            save_json({"stopped_at": utc_now()}, config["cache_root"] / "server.json")


def request_stop(config: dict):
    python = ROOT / ".venv/Scripts/pythonw.exe" if os.name == "nt" else Path(sys.executable)
    args = ["--stop"] + (["--viewer"] if config.get("mode") == "viewer" else [])
    subprocess.Popen([str(python), str(ROOT / "scripts/launch_dashboard.py"), *args], cwd=ROOT,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)


def report_error(error, config=None):
    config = config or load_config()
    save_json({"at": utc_now(), "error": str(error)}, config["cache_root"] / "launcher_error.json")
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, str(error), "CME 시장 대시보드", 0x10)
