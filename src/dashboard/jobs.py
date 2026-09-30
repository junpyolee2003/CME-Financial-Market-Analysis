"""Single local refresh worker, immutable run folders, explicit publication."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date
import os
import hashlib
import importlib.metadata
from pathlib import Path
import subprocess
import sys
import time

import psutil

from src.dashboard.common import ROOT, new_id, read_json, read_table, save_json, save_table, utc_now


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


def start_refresh(config: dict, as_of: date, *, full=False) -> str:
    if config.get("mode") == "viewer":
        raise PermissionError("팀원 열람 모드에서는 API 갱신을 실행할 수 없습니다.")
    cache = config["cache_root"]
    with file_lock(cache / "launch.lock"):
        state = job_state(config)
        if state.get("state") in {"running", "queued"}:
            return state["run_id"]
        run_id = new_id()
        command = [sys.executable, str(ROOT / "scripts/refresh_dashboard.py"), "--as-of", str(as_of), "--run-id", run_id]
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


def refresh(config: dict, as_of: date, *, run_id=None, full=False) -> int:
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
                regime = run_model(config, run_dir, as_of, status, vintages)
            except Exception as exc:
                regime = {"status": "blocked", "message": str(exc)}
                save_json(regime, run_dir / "regime/summary.json")
            summary = {"run_id": run_id, "as_of": str(as_of), "collected_at": utc_now(),
                "elapsed_seconds": round(time.monotonic() - started, 2),
                "sources": status.status.value_counts().to_dict(), "vintages": vintages.status.value_counts().to_dict(),
                "regime": regime,
                "config_sha256": hashlib.sha256((ROOT / "config/dashboard.yaml").read_bytes()).hexdigest(),
                "source_code_sha256": code_hashes,
                "runtime": {name: importlib.metadata.version(name) for name in ("pandas", "numpy", "scikit-learn", "streamlit", "plotly")}}
            save_json(summary, run_dir / "manifest.json")
            save_json({"run_id": run_id}, cache / "latest.json")
            success = (status.status == "ok").all() and (vintages.status == "ok").all() and regime["status"] == "ready"
            save_json({**state, "state": "complete" if success else "partial", "ended_at": utc_now(),
                "message": "갱신 완료" if success else "일부 갱신 실패/레짐 차단 — 데이터 상태 확인",
                "elapsed_seconds": summary["elapsed_seconds"]}, cache / "job.json")
            print(summary["sources"], "regime:", regime["status"], flush=True)
            return 0 if success else 1
        except Exception as exc:
            save_json({**state, "state": "failed", "message": str(exc), "ended_at": utc_now()}, cache / "job.json")
            raise


def record_regime(config: dict, kind: str) -> dict:
    """Append one explicit operating record from the latest validated refresh."""
    if config.get("mode") == "viewer":
        raise PermissionError("Team viewer cannot record regimes.")
    if kind not in {"provisional", "weekly"}:
        raise ValueError("Invalid regime record kind")
    cache = config["cache_root"]
    with file_lock(cache / "refresh.lock"):
        if job_state(config).get("state") in {"queued", "running"}:
            raise RuntimeError("A data refresh is still running")
        pointer = read_json(cache / "latest.json", {})
        run_id = pointer.get("run_id")
        if not run_id or not all(c.isalnum() or c in "_-" for c in run_id):
            raise ValueError("No validated data refresh is available")
        run_dir = cache / "runs" / run_id
        manifest = read_json(run_dir / "manifest.json", {})
        candidate = read_json(run_dir / "regime/summary.json", {})
        if candidate.get("status") != "ready" or manifest.get("run_id") != run_id:
            raise ValueError("The latest refresh has no validated regime candidate")
        if any(k != "ok" and n for k, n in manifest.get("sources", {}).items()):
            raise ValueError("The latest refresh contains failed/stale sources")
        if any(k != "ok" and n for k, n in manifest.get("vintages", {}).items()):
            raise ValueError("The latest refresh contains failed/stale vintages")
        if not manifest.get("sources") or not manifest.get("vintages"):
            raise ValueError("Refresh status is incomplete")
        history = read_table(run_dir / "regime/history")
        if history.empty:
            raise ValueError("The validated regime history is missing")
        records = run_dir / "regime/records"
        for existing in records.glob("*/summary.json"):
            if read_json(existing, {}).get("kind") == kind:
                raise ValueError("This refresh already has a record of that kind")
        record_id = new_id()
        record_dir = records / record_id
        record_dir.mkdir(parents=True, exist_ok=False)
        save_table(history.tail(1), record_dir / "recorded_signal")
        summary = {**candidate, "status": "ok", "kind": kind, "recorded_at": utc_now(),
                   "record_id": record_id}
        save_json(summary, record_dir / "summary.json")
        save_json({"run_id": run_id, "record_id": record_id}, cache / "last_regime.json")
        return summary
