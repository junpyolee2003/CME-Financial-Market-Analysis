"""Allowlisted, credential-free dashboard snapshots without EODHD/MOVE."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
from urllib.parse import quote, urlsplit, urlunsplit
from zipfile import ZipFile, ZIP_DEFLATED

import pandas as pd

from src.dashboard.common import ROOT, read_json, read_table, save_json, save_table, utc_now

SCHEMA = 1
MAX_BYTES = 200 * 1024**2
IDENTIFIER = re.compile(r"^[A-Za-z0-9_-]+$")
TOKEN_QUERY = re.compile(rb"(?:api_token|api_key|access_token|authorization)\s*[=:]\s*[\"']?[A-Za-z0-9_-]{12,}", re.I)
SOURCE_FIELDS = {
    "provider", "symbol", "name", "group", "unit", "change", "model",
    "description", "frequency", "max_days", "max_weekdays", "maturity", "stress",
    "source_url", "date_column", "value_column", "adjusted", "transform", "periods",
}
META_FIELDS = {
    "id", "symbol", "title", "name", "notes", "units", "units_short", "frequency",
    "frequency_short", "seasonal_adjustment", "seasonal_adjustment_short",
    "observation_start", "observation_end", "last_updated", "source_url", "columns",
    "instrumentType", "exchangeName", "longName", "shortName", "currency", "exchangeTimezoneName",
}
STATUS_FIELDS = [
    "series_id", "name", "provider", "symbol", "frequency", "units", "status",
    "as_of", "cutoff", "collected_at", "start_date", "end_date", "n_obs",
    "model_input", "source_url", "expected_reference_month",
]
SUMMARY_FIELDS = {
    "status", "effective_date", "requested_as_of", "recorded_at", "kind", "run_id",
    "baseline_id", "baseline_verified", "calibration_rows", "training_unchanged",
    "calibration_sha256", "latest", "history_note",
}
REGIME_FIELDS = {
    "AsOf_Date", "date", "Cluster", "KMeans_Macro_Regime", "Cluster_Distance",
    "KMeans_Confidence", "Reflation_Score", "Overheating_Score", "Stagflation_Score",
    "Disinflation_Score", "Economic_Engine_Regime", "Economic_Confidence",
    "Risk_Overlay", "Market_Risk_Score", "Gold_Momentum_Z", "Copper_Momentum_Z",
    "Natural_Gas_Momentum_Z", "Wheat_Momentum_Z", "Engine_Agreement",
    "Final_Regime", "Final_Confidence", "Data_Status",
}
MACRO_FIELDS = {
    "AsOf_Date", "date", "Growth_Level", "Growth_Momentum", "Growth_State",
    "Inflation_Level", "Inflation_Momentum", "Inflation_State",
    "Financial_Tightness_Level", "Financial_Tightness_Momentum", "Financial_Tightness_State",
    "Yield_Slope_Factor", "Yield_Steepening_Momentum", "2s10s_Level", "2s10s_Momentum",
}
REGIME_NOTE = (
    "레짐 결과는 운영자의 기존 31개 입력 모델(MOVE 포함)에서 계산된 결과입니다. "
    "MOVE 원천·시계열·입력값·모델 객체는 공유하지 않습니다. "
    "이 패키지는 열람용이며 동일 모델 재학습·재산출용 전체 입력이 아닙니다."
)


def _identifier(value: str) -> str:
    if not IDENTIFIER.fullmatch(value):
        raise ValueError("invalid snapshot identifier")
    return value


def _public_url(value: str) -> str:
    u = urlsplit(str(value))
    if u.username or u.password:
        raise ValueError("credential URL cannot be shared")
    return urlunsplit((u.scheme, u.netloc, u.path, "", ""))


def _known_secrets(config: dict) -> list[bytes]:
    values = []
    for name, value in os.environ.items():
        if ("KEY" in name or "TOKEN" in name) and value and len(value) >= 12:
            values.append(value)
    for relative in config.get("env_files", []):
        path = ROOT / relative
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and not key.startswith("#") and ("KEY" in key or "TOKEN" in key):
                value = value.strip().strip('"').strip("'")
                if len(value) >= 12:
                    values.append(value)
    return list({v.encode() for value in values for v in (value, quote(value, safe=""))})


def _check_payload(payload: bytes, secrets: list[bytes]) -> None:
    if any(secret in payload for secret in secrets) or TOKEN_QUERY.search(payload):
        raise ValueError("credential detected; snapshot was not published")


def _public_config(config: dict) -> dict:
    sources = {}
    for key, spec in config["sources"].items():
        _identifier(key)
        if key == "MOVE" or spec["provider"] == "eodhd":
            continue
        item = {k: v for k, v in spec.items() if k in SOURCE_FIELDS}
        if "source_url" in item:
            item["source_url"] = _public_url(item["source_url"])
        sources[key] = item
    ratios = {
        k: v for k, v in config["ratios"].items()
        if v["numerator"] in sources and v["denominator"] in sources
    }
    for key in ratios:
        _identifier(key)
    ids = set(sources) | set(ratios)
    return {"sources": sources, "ratios": ratios,
            "default_indicators": [k for k in config["default_indicators"] if k in ids]}


def _table_columns(frame: pd.DataFrame, columns: set | list) -> pd.DataFrame:
    return frame[[c for c in frame.columns if c in columns]].copy()


def export_snapshot(config: dict, *, output: Path | None = None, run_id: str | None = None) -> Path:
    if config.get("mode") == "viewer":
        raise PermissionError("operator exports snapshots; viewer only imports")
    cache = config["cache_root"]
    run_id = _identifier(run_id or read_json(cache / "latest.json", {})["run_id"])
    run = cache / "runs" / run_id
    original = read_json(run / "manifest.json")
    records = sorted((run / "regime/records").glob("*/summary.json"))
    if records:
        record_dir = records[-1].parent
        recorded = read_json(record_dir / "summary.json", {})
    elif original and original["regime"]["status"] == "ok":
        record_dir = run / "regime"
        recorded = read_json(record_dir / "summary.json", {})
    else:
        record_dir, recorded = None, {}
    if recorded.get("status") != "ok":
        raise ValueError("An explicit regime record is required before sharing this run.")
    public = _public_config(config)
    ids = set(public["sources"])
    output = Path(output or cache / "shared_exports" / f"cme-dashboard-data-{original['as_of']}.zip").resolve()
    if output.exists():
        raise FileExistsError("기존 공유 ZIP을 덮어쓰지 않습니다. 다른 --output 경로를 지정하세요.")
    output.parent.mkdir(parents=True, exist_ok=True)
    secrets = _known_secrets(config)
    with tempfile.TemporaryDirectory(prefix="cme-share-") as directory:
        stage = Path(directory)
        public_run = stage / "runs" / run_id
        for key in sorted(ids):
            frame = read_table(run / "series" / key)
            if frame.empty:
                raise ValueError(f"공유 시계열 누락: {key}")
            frame = _table_columns(frame, {"date", "value", "raw_close"})
            _check_payload(frame.to_csv(index=False).encode(), secrets)
            save_table(frame, public_run / "series" / key)
            info = read_json(run / "metadata" / f"{key}.json", {})
            meta = {k: v for k, v in info.items() if k in META_FIELDS}
            if "source_url" in meta:
                meta["source_url"] = _public_url(meta["source_url"])
            save_json(meta, stage / "metadata" / f"{key}.json")
        status = read_table(run / "status")
        status = _table_columns(status.loc[status.series_id.isin(ids) & (status.provider != "eodhd")], STATUS_FIELDS)
        if set(status.series_id) != ids or status.series_id.duplicated().any():
            raise ValueError("공유 시계열 상태 누락/중복")
        if "source_url" in status:
            status["source_url"] = status.source_url.map(_public_url)
        status["message"] = ""  # Exception messages/request URLs are not exported.
        save_table(status, public_run / "status")
        for name in ("vintage_status", "release_calendar"):
            frame = read_table(run / name)
            if frame.empty:
                raise ValueError(f"공유 검사 자료 누락: {name}")
            if "message" in frame:
                frame["message"] = ""
            save_table(frame, public_run / name)
        for name, columns in (("history", REGIME_FIELDS), ("recorded_signal", REGIME_FIELDS), ("macro", MACRO_FIELDS)):
            frame = read_table((record_dir if name == "recorded_signal" else run / "regime") / name)
            if frame.empty:
                raise ValueError(f"공유 레짐 자료 누락: {name}")
            save_table(_table_columns(frame, columns), public_run / "regime" / name)
        audit = read_table(run / "regime/input_audit")
        if not audit.empty:
            audit = audit.loc[~audit.Series.str.upper().str.startswith("MOVE") & (audit.Source.str.lower() != "eodhd")]
            save_table(_table_columns(audit, {"as_of", "Series", "Reference_Date", "Available_Date_Final", "Value", "Source", "method"}), public_run / "regime/input_audit")
        summary = recorded
        summary = {k: v for k, v in summary.items() if k in SUMMARY_FIELDS}
        summary["latest"] = {k: v for k, v in summary["latest"].items() if k in REGIME_FIELDS}
        summary["sharing_note"] = REGIME_NOTE
        save_json(summary, public_run / "regime/summary.json")
        manifest = {k: original[k] for k in ("run_id", "as_of", "collected_at", "elapsed_seconds", "runtime")}
        manifest["kind"] = summary["kind"]
        manifest.update(sources=status.status.value_counts().to_dict(),
                        vintages=original["vintages"], regime=summary, sharing_note=REGIME_NOTE)
        save_json(manifest, public_run / "manifest.json")
        save_json(public, stage / "viewer_config.json")
        for name in ("latest.json", "last_regime.json"):
            save_json({"run_id": run_id}, stage / name)
        (stage / "README.txt").write_text(
            "CME 팀원용 데이터 스냅숏\nMOVE/EODHD 제외 · API 키 및 로그 제외\n"
            "scripts/share_dashboard.py import <ZIP> 실행 후 scripts/launch_dashboard.py --viewer 실행\n"
            + REGIME_NOTE + "\n", encoding="utf-8-sig")
        files = []
        for path in sorted(stage.rglob("*")):
            if not path.is_file():
                continue
            payload = path.read_bytes()
            _check_payload(payload, secrets)
            files.append({"path": path.relative_to(stage).as_posix(), "size": len(payload),
                          "sha256": hashlib.sha256(payload).hexdigest()})
        share = {"schema_version": SCHEMA, "run_id": run_id, "as_of": original["as_of"],
                 "effective_date": summary["effective_date"], "exported_at": utc_now(),
                 "source_count": len(ids), "ratio_count": len(public["ratios"]),
                 "excluded_series": ["MOVE"], "excluded_providers": ["eodhd"],
                 "regime_note": REGIME_NOTE, "files": files}
        save_json(share, stage / "sharing_manifest.json")
        with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".zip.tmp", delete=False) as tmp:
            temp_zip = Path(tmp.name)
        try:
            with ZipFile(temp_zip, "w", ZIP_DEFLATED, compresslevel=6) as archive:
                for path in sorted(stage.rglob("*")):
                    if path.is_file():
                        archive.write(path, path.relative_to(stage).as_posix())
            temp_zip.replace(output)
        finally:
            temp_zip.unlink(missing_ok=True)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_suffix(".zip.sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii")
    return output


def _safe_member(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if path.is_absolute() or "\\" in name or ":" in name or any(x in {"", ".", ".."} for x in name.split("/")):
        raise ValueError("unsafe ZIP path")
    return path


def _allowed_paths(public: dict, run_id: str) -> set[str]:
    prefix = f"runs/{run_id}"
    allowed = {"README.txt", "viewer_config.json", "latest.json", "last_regime.json"}
    for key in public["sources"]:
        _identifier(key)
        if key == "MOVE" or public["sources"][key]["provider"] == "eodhd":
            raise ValueError("MOVE/EODHD is not allowed in a viewer snapshot")
        allowed.add(f"metadata/{key}.json")
        for suffix in ("csv", "parquet"):
            allowed.add(f"{prefix}/series/{key}.{suffix}")
    for name in ("status", "vintage_status", "release_calendar"):
        for suffix in ("csv", "parquet"):
            allowed.add(f"{prefix}/{name}.{suffix}")
    for name in ("history", "macro", "recorded_signal", "input_audit"):
        for suffix in ("csv", "parquet"):
            allowed.add(f"{prefix}/regime/{name}.{suffix}")
    allowed |= {f"{prefix}/manifest.json", f"{prefix}/regime/summary.json"}
    return allowed


def import_snapshot(archive_path: Path, *, target: Path | None = None) -> dict:
    target = Path(target or ROOT / "data/update_cache/dashboard_viewer").resolve()
    operator = ROOT / "data/update_cache/dashboard"
    if target == operator.resolve() or operator.resolve() in target.parents:
        raise ValueError("팀원 ZIP은 운영자 캐시에 가져올 수 없습니다.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive_path) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        if len(names) > 1000 or len(set(names)) != len(names) or sum(e.file_size for e in entries) > MAX_BYTES:
            raise ValueError("invalid ZIP size or duplicate entry")
        for entry in entries:
            _safe_member(entry.filename)
            if entry.is_dir() or (entry.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("directories/symlinks are not accepted")
        share = json.loads(archive.read("sharing_manifest.json"))
        if share.get("schema_version") != SCHEMA or share.get("excluded_providers") != ["eodhd"]:
            raise ValueError("unsupported sharing manifest")
        run_id = _identifier(share["run_id"])
        public = json.loads(archive.read("viewer_config.json"))
        allowed = _allowed_paths(public, run_id)
        listed = {f["path"]: f for f in share["files"]}
        if len(listed) != len(share["files"]) or set(names) != set(listed) | {"sharing_manifest.json"}:
            raise ValueError("ZIP contents do not match checksum manifest")
        if not set(listed).issubset(allowed):
            raise ValueError("snapshot contains a file outside the sharing allowlist")
        for key in public["sources"]:
            for suffix in ("csv", "parquet"):
                if f"runs/{run_id}/series/{key}.{suffix}" not in listed:
                    raise ValueError("incomplete shared series")
        mandatory = {"viewer_config.json", "latest.json", "last_regime.json",
                     f"runs/{run_id}/manifest.json", f"runs/{run_id}/regime/summary.json",
                     f"runs/{run_id}/status.parquet", f"runs/{run_id}/regime/history.parquet"}
        if not mandatory.issubset(listed) or share["source_count"] != len(public["sources"]):
            raise ValueError("incomplete snapshot")
        for pointer in ("latest.json", "last_regime.json"):
            if json.loads(archive.read(pointer)) != {"run_id": run_id}:
                raise ValueError("snapshot pointer mismatch")
        with tempfile.TemporaryDirectory(dir=target.parent, prefix="cme-import-") as directory:
            stage = Path(directory)
            for name, info in listed.items():
                payload = archive.read(name)
                if len(payload) != info["size"] or hashlib.sha256(payload).hexdigest() != info["sha256"]:
                    raise ValueError("snapshot checksum mismatch")
                _check_payload(payload, [])
                p = stage.joinpath(*_safe_member(name).parts)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(payload)
            status = read_table(stage / "runs" / run_id / "status")
            if set(status.series_id) != set(public["sources"]) or "eodhd" in set(status.provider):
                raise ValueError("shared status contains excluded/missing data")
            audit = read_table(stage / "runs" / run_id / "regime/input_audit")
            if not audit.empty and (audit.Series.str.upper().str.startswith("MOVE").any() or (audit.Source.str.lower() == "eodhd").any()):
                raise ValueError("shared audit contains excluded data")
            dest_run = target / "runs" / run_id
            staged_run = stage / "runs" / run_id
            if dest_run.exists():
                for item in share["files"]:
                    prefix = f"runs/{run_id}/"
                    if item["path"].startswith(prefix):
                        old = target / item["path"]
                        if not old.is_file() or hashlib.sha256(old.read_bytes()).hexdigest() != item["sha256"]:
                            raise ValueError("existing snapshot run differs; nothing was overwritten")
            else:
                dest_run.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(staged_run), str(dest_run))
            for key in public["sources"]:
                save_json(read_json(stage / "metadata" / f"{key}.json", {}), target / "metadata" / f"{key}.json")
            save_json(public, target / "viewer_config.json")
            save_json(share, target / "sharing_manifest.json")
            for name in ("last_regime.json", "latest.json"):
                save_json({"run_id": run_id}, target / name)
    return share
