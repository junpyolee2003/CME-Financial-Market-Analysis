from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "config/dashboard.yaml"


def load_config(path: Path = CONFIG, *, mode: str | None = None, cache_root: Path | None = None) -> dict:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    for key in ("collector_root", "cache_root", "regime_config"):
        config[key] = (ROOT / config[key]).resolve()
    config["mode"] = mode or os.environ.get("CME_DASHBOARD_MODE", "operator")
    if config["mode"] not in {"operator", "viewer"}:
        raise ValueError("invalid dashboard mode")
    if config["mode"] == "viewer":
        config["cache_root"] = Path(cache_root or os.environ.get("CME_DASHBOARD_VIEWER_CACHE", ROOT / "data/update_cache/dashboard_viewer")).resolve()
        shared = config["cache_root"] / "viewer_config.json"
        if shared.exists():
            public = read_json(shared)
            for key in ("sources", "ratios", "default_indicators"):
                config[key] = public[key]
        config["sources"] = {k: v for k, v in config["sources"].items() if k != "MOVE" and v["provider"] != "eodhd"}
        config["ratios"] = {k: v for k, v in config["ratios"].items() if v["numerator"] in config["sources"] and v["denominator"] in config["sources"]}
        config["env_files"] = []
        config["port"] = int(config["port"]) + 1
    return config


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "_" + uuid4().hex[:8]


def completed_cutoff(as_of: date, now: datetime | None = None) -> date:
    """Exclude the current ET calendar date even after close (conservative)."""
    today_et = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("America/New_York")).date()
    return min(as_of, today_et - timedelta(days=1))


def save_table(frame: pd.DataFrame, stem: Path) -> None:
    stem.parent.mkdir(parents=True, exist_ok=True)
    for suffix in (".parquet", ".csv"):
        path = stem.with_suffix(suffix)
        temp = path.with_name(path.name + "." + uuid4().hex + ".tmp")
        if suffix == ".parquet":
            frame.to_parquet(temp, index=False)
        else:
            frame.to_csv(temp, index=False, encoding="utf-8-sig")
        temp.replace(path)


def save_json(value: dict | list, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    temp.replace(path)


def read_json(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def read_table(stem: Path) -> pd.DataFrame:
    path = stem.with_suffix(".parquet")
    if path.exists():
        return pd.read_parquet(path)
    path = stem.with_suffix(".csv")
    return pd.read_csv(path, encoding="utf-8-sig") if path.exists() else pd.DataFrame()


def clean_series(frame: pd.DataFrame, date_col="date", value_col="value") -> pd.DataFrame:
    result = pd.DataFrame({
        "date": pd.to_datetime(frame[date_col], errors="coerce", utc=True).dt.tz_localize(None).dt.normalize(),
        "value": pd.to_numeric(frame[value_col], errors="coerce"),
    }).dropna(subset=["date"])
    return result.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
