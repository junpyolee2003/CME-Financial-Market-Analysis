"""Single local refresh worker, immutable run folders, explicit publication."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime
import os
import hashlib
import importlib.metadata
from pathlib import Path
import subprocess
import sys
import time

import psutil

from src.dashboard.common import ROOT, load_config, new_id, read_json, save_json, utc_now


@contextmanager
def file_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        handle.seek(0, 2)
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def process_matches(state: dict, marker: str) -> bool:
    try:
        proc = psutil.Process(int(state["pid"]))
        return abs(proc.create_time() - float(state["process_created"])) < 1 and marker in " ".join(proc.cmdline())
    except (KeyError, ValueError, psutil.Error):
        return False


def job_state(config: dict) -> dict:
    state = read_json(config["cache_root"] / "job.json", {})
    if state.get("state") in {"running", "queued"} and not process_matches(state, "refresh_dashboard.py"):
        return {**state, "state": "interrupted", "message": "갱신 프로세스가 종료되었습니다. 다시 갱신할 수 있습니다."}
    return state


def start_refresh(config: dict, as_of: date, *, full=False, kind="provisional") -> str:
    if config.get("mode") == "viewer":
        raise PermissionError("팀원 열람 모드에서는 API 갱신을 실행할 수 없습니다.")
    cache = config["cache_root"]
    with file_lock(cache / "launch.lock"):
        state = job_state(config)
        if state.get("state") in {"running", "queued"}:
            return state["run_id"]
        run_id = new_id()
        command = [sys.executable, str(ROOT / "scripts/refresh_dashboard.py"), "--as-of", str(as_of), "--run-id", run_id, "--kind", kind]
        if full:
            command.append("--full")
        log_path = cache / "logs" / f"{run_id}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        save_json({"state": "queued", "run_id": run_id, "pid": proc.pid,
            "process_created": psutil.Process(proc.pid).create_time(), "as_of": str(as_of),
            "message": "갱신 준비", "started_at": utc_now()}, cache / "job.json")
        return run_id


def refresh(config: dict, as_of: date, *, run_id=None, full=False, kind="provisional") -> int:
    if config.get("mode") == "viewer":
        raise PermissionError("팀원 열람 모드에서는 API 갱신을 실행할 수 없습니다.")
    if as_of > date.today():
        raise ValueError("미래 날짜로 운영 갱신할 수 없습니다.")
    from src.dashboard.data import refresh_sources, refresh_vintages
    from src.dashboard.model import prepare_baseline, run_model
    cache = config["cache_root"]
    run_id = run_id or new_id()
    if not all(c.isalnum() or c in "_-" for c in run_id):
        raise ValueError("invalid run_id")
    with file_lock(cache / "refresh.lock"):
        # Wait until start_refresh has published queued state; direct CLI needs no wait.
        with file_lock(cache / "launch.lock"):
            state = {"state": "running", "run_id": run_id, "pid": os.getpid(),
                "process_created": psutil.Process().create_time(), "as_of": str(as_of), "started_at": utc_now()}
        run_dir = cache / "runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=False)
        save_json(config, run_dir / "config_snapshot.json")
        code_hashes = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in sorted((ROOT / "src/dashboard").glob("*.py"))}
        started = time.monotonic()

        def progress(message):
            print(message, flush=True)
            save_json({**state, "message": message}, cache / "job.json")

        try:
            progress("동결 모델 기준선 검증")
            prepare_baseline(config)
            status = refresh_sources(config, as_of, run_dir, full=full, progress=progress)
            vintages = refresh_vintages(config, as_of, run_dir, progress=progress)
            progress("31개 모델 입력 점검 및 레짐 산출")
            try:
                regime = run_model(config, run_dir, as_of, status, vintages, kind=kind)
            except Exception as exc:
                regime = {"status": "blocked", "message": str(exc)}
                save_json(regime, run_dir / "regime/summary.json")
            summary = {"run_id": run_id, "as_of": str(as_of), "collected_at": utc_now(),
                "elapsed_seconds": round(time.monotonic() - started, 2),
                "sources": status.status.value_counts().to_dict(), "vintages": vintages.status.value_counts().to_dict(),
                "regime": regime, "kind": kind,
                "config_sha256": hashlib.sha256((ROOT / "config/dashboard.yaml").read_bytes()).hexdigest(),
                "source_code_sha256": code_hashes,
                "runtime": {name: importlib.metadata.version(name) for name in ("pandas", "numpy", "scikit-learn", "streamlit", "plotly")}}
            save_json(summary, run_dir / "manifest.json")
            save_json({"run_id": run_id}, cache / "latest.json")
            if regime["status"] == "ok":
                save_json({"run_id": run_id}, cache / "last_regime.json")
            success = (status.status == "ok").all() and (vintages.status == "ok").all() and regime["status"] == "ok"
            save_json({**state, "state": "complete" if success else "partial", "ended_at": utc_now(),
                "message": "갱신 완료" if success else "일부 갱신 실패/레짐 차단 — 데이터 상태 확인",
                "elapsed_seconds": summary["elapsed_seconds"]}, cache / "job.json")
            print(summary["sources"], "regime:", regime["status"], flush=True)
            return 0 if success else 1
        except Exception as exc:
            save_json({**state, "state": "failed", "message": str(exc), "ended_at": utc_now()}, cache / "job.json")
            raise
