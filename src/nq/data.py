"""NQ Part 0 source catalog, release-aware views, and immutable collection runs."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
from io import BytesIO
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
from typing import Any, Mapping
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

import pandas as pd
import yaml

from src.nq.quality import (
    QUALITY_COLUMNS,
    freshness_status,
    has_errors,
    validate_generic,
)


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config" / "nq_sources_v1.yaml"
USER_AGENT = "CME-NQ-Part0/1.0 research@example.invalid"
INVENTORY_COLUMNS = [
    "series_id",
    "name",
    "category",
    "provider",
    "source_tier",
    "frequency",
    "start_date",
    "end_date",
    "n_obs",
    "n_missing",
    "latest_date",
    "freshness_status",
    "availability_status",
    "critical",
    "backtest_allowed",
    "live_signal_allowed",
    "release_aware",
    "file_path",
    "notes",
]


class NQDataError(RuntimeError):
    """A source or configuration failed explicit Part 0 requirements."""


@dataclass(frozen=True)
class NQSourceSpec:
    series_id: str
    name: str
    provider: str
    symbol: str
    category: str
    frequency: str
    source_tier: str
    start_date: date
    date_column: str
    value_column: str
    max_age_business_days: int
    critical: bool
    backtest_allowed: bool
    live_signal_allowed: bool
    release_aware: bool
    availability_status: str
    collection_mode: str
    notes: str
    file_path: Path | None = None
    source_url: str | None = None
    api_key_env: str | None = None


def load_source_specs(path: Path = DEFAULT_CONFIG) -> tuple[dict[str, NQSourceSpec], Mapping[str, Any]]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if config.get("schema_version") != 1:
        raise ValueError("NQ sources config schema_version must be 1")
    specs: dict[str, NQSourceSpec] = {}
    allowed_availability = {
        "AVAILABLE",
        "AVAILABLE_BUT_INSUFFICIENT",
        "MISSING",
        "EXTERNAL_REQUIRED",
        "LICENSED_REQUIRED",
        "MANUAL_REQUIRED",
    }
    for series_id, raw in config.get("series", {}).items():
        availability = str(raw["availability_status"])
        if availability not in allowed_availability:
            raise ValueError(f"invalid availability_status for {series_id}: {availability}")
        file_path = raw.get("file_path")
        specs[str(series_id)] = NQSourceSpec(
            series_id=str(series_id),
            name=str(raw["name"]),
            provider=str(raw["provider"]),
            symbol=str(raw["symbol"]),
            category=str(raw["category"]),
            frequency=str(raw["frequency"]),
            source_tier=str(raw["source_tier"]),
            start_date=date.fromisoformat(str(raw["start_date"])),
            date_column=str(raw["date_column"]),
            value_column=str(raw["value_column"]),
            max_age_business_days=int(raw["max_age_business_days"]),
            critical=bool(raw["critical"]),
            backtest_allowed=bool(raw["backtest_allowed"]),
            live_signal_allowed=bool(raw["live_signal_allowed"]),
            release_aware=bool(raw["release_aware"]),
            availability_status=availability,
            collection_mode=str(raw["collection_mode"]),
            notes=str(raw.get("notes", "")),
            file_path=(ROOT / str(file_path)).resolve() if file_path else None,
            source_url=str(raw["source_url"]) if raw.get("source_url") else None,
            api_key_env=str(raw["api_key_env"]) if raw.get("api_key_env") else None,
        )
    if not specs:
        raise ValueError("NQ sources config contains no series")
    return specs, config


def filter_as_of(
    frame: pd.DataFrame,
    *,
    as_of: date,
    observation_column: str,
    available_at_column: str | None = None,
) -> pd.DataFrame:
    """Create a point-in-time view using backward availability, never outcomes."""

    if observation_column not in frame:
        raise ValueError(f"missing observation column: {observation_column}")
    work = frame.copy()
    observed = pd.to_datetime(work[observation_column], errors="raise", utc=True).dt.tz_localize(None)
    mask = observed.dt.date.le(as_of)
    if available_at_column is not None:
        if available_at_column not in work:
            raise ValueError(f"missing available-at column: {available_at_column}")
        available = pd.to_datetime(work[available_at_column], errors="raise", utc=True).dt.tz_localize(None)
        mask &= available.dt.date.le(as_of)
    return work.loc[mask].reset_index(drop=True)


def backward_asof_join(
    left: pd.DataFrame,
    right: pd.DataFrame,
    *,
    left_time: str,
    available_at: str,
    by: str | None = None,
) -> pd.DataFrame:
    """Join only information available at or before each left timestamp."""

    lframe = left.copy()
    rframe = right.copy()
    lframe[left_time] = pd.to_datetime(lframe[left_time], errors="raise")
    rframe[available_at] = pd.to_datetime(rframe[available_at], errors="raise")
    sort_left = [left_time] if by is None else [by, left_time]
    sort_right = [available_at] if by is None else [by, available_at]
    return pd.merge_asof(
        lframe.sort_values(sort_left),
        rframe.sort_values(sort_right),
        left_on=left_time,
        right_on=available_at,
        by=by,
        direction="backward",
        allow_exact_matches=True,
    )


def _request_bytes(url: str, timeout: int = 60) -> bytes:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:
        return response.read()


def _fetch_cboe(spec: NQSourceSpec) -> pd.DataFrame:
    if not spec.source_url:
        raise NQDataError(f"{spec.series_id}: source_url is missing")
    try:
        frame = pd.read_csv(BytesIO(_request_bytes(spec.source_url)))
    except Exception as exc:
        raise NQDataError(f"{spec.series_id}: Cboe CSV is unavailable or malformed") from exc
    required = {spec.date_column, spec.value_column}
    if not required.issubset(frame.columns):
        raise NQDataError(f"{spec.series_id}: Cboe response missing {sorted(required - set(frame.columns))}")
    return frame


def _fetch_fred(spec: NQSourceSpec, as_of: date) -> pd.DataFrame:
    if not spec.source_url or not spec.api_key_env:
        raise NQDataError(f"{spec.series_id}: incomplete FRED configuration")
    key = os.environ.get(spec.api_key_env, "").strip()
    if not key:
        raise NQDataError(f"{spec.series_id}: {spec.api_key_env} is unavailable")
    query = urlencode(
        {
            "series_id": spec.symbol,
            "api_key": key,
            "file_type": "json",
            "observation_start": spec.start_date.isoformat(),
            "observation_end": as_of.isoformat(),
            "realtime_start": as_of.isoformat(),
            "realtime_end": as_of.isoformat(),
        }
    )
    try:
        body = json.loads(_request_bytes(f"{spec.source_url}?{query}").decode("utf-8"))
        observations = body["observations"]
    except Exception as exc:
        raise NQDataError(f"{spec.series_id}: invalid FRED observations response") from exc
    frame = pd.DataFrame(observations)
    required = {"date", "value", "realtime_start", "realtime_end"}
    if not required.issubset(frame.columns):
        raise NQDataError(f"{spec.series_id}: FRED response missing required columns")
    return frame[["date", "value", "realtime_start", "realtime_end"]]


def _atomic_csv(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    frame.to_csv(temporary, index=False, encoding="utf-8")
    temporary.replace(path)


def _display_path(path: Path | None) -> str:
    if path is None:
        return ""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def collect_supported_sources(
    specs: Mapping[str, NQSourceSpec], as_of: date
) -> pd.DataFrame:
    """Refresh only explicitly supported official sources; catalog others."""

    rows: list[dict[str, object]] = []
    for spec in specs.values():
        status = "NOT_REQUESTED"
        message = "catalog or existing repository source"
        collected = False
        try:
            if spec.collection_mode == "cboe_csv":
                frame = _fetch_cboe(spec)
                _atomic_csv(frame, spec.file_path)  # type: ignore[arg-type]
                status, message, collected = "COLLECTED", "official Cboe CSV refreshed", True
            elif spec.collection_mode == "fred":
                frame = _fetch_fred(spec, as_of)
                _atomic_csv(frame, spec.file_path)  # type: ignore[arg-type]
                status, message, collected = "COLLECTED", "official FRED as-of observations refreshed", True
            elif spec.collection_mode == "existing":
                status = "REUSED" if spec.file_path and spec.file_path.exists() else "MISSING"
                message = "existing repository file reused" if status == "REUSED" else "configured repository file is missing"
            elif spec.collection_mode == "catalog_only":
                status, message = "CATALOG_ONLY", spec.availability_status
            else:
                raise NQDataError(f"unsupported collection_mode: {spec.collection_mode}")
        except Exception as exc:
            status, message = "FAILED", f"{type(exc).__name__}: {exc}"
        rows.append(
            {
                "series_id": spec.series_id,
                "collection_status": status,
                "collected": collected,
                "message": message,
                "file_path": _display_path(spec.file_path),
            }
        )
    return pd.DataFrame(rows)


def _read_frame(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".parquet":
        return pd.read_parquet(path)
    return pd.read_csv(path, encoding="utf-8-sig")


def _summarize_spec(
    spec: NQSourceSpec, as_of: date
) -> tuple[dict[str, object], pd.DataFrame, dict[str, object]]:
    row: dict[str, object] = {
        "series_id": spec.series_id,
        "name": spec.name,
        "category": spec.category,
        "provider": spec.provider,
        "source_tier": spec.source_tier,
        "frequency": spec.frequency,
        "start_date": "",
        "end_date": "",
        "n_obs": 0,
        "n_missing": 0,
        "latest_date": "",
        "freshness_status": "BLOCKED" if spec.availability_status in {"EXTERNAL_REQUIRED", "LICENSED_REQUIRED", "MANUAL_REQUIRED"} else "MISSING",
        "availability_status": spec.availability_status,
        "critical": spec.critical,
        "backtest_allowed": spec.backtest_allowed,
        "live_signal_allowed": spec.live_signal_allowed,
        "release_aware": spec.release_aware,
        "file_path": _display_path(spec.file_path),
        "notes": spec.notes,
    }
    freshness = {
        "series_id": spec.series_id,
        "frequency": spec.frequency,
        "critical": spec.critical,
        "max_age_business_days": spec.max_age_business_days,
        "latest_date": "",
        "age_business_days": None,
        "status": row["freshness_status"],
        "message": spec.availability_status,
    }
    if not spec.file_path or not spec.file_path.exists():
        return row, pd.DataFrame(columns=QUALITY_COLUMNS), freshness
    try:
        frame = _read_frame(spec.file_path)
    except Exception as exc:
        flags = pd.DataFrame(
            [{"series_id": spec.series_id, "row_number": None, "date": None, "contract": None, "severity": "ERROR", "flag": "MALFORMED_SOURCE", "message": str(exc)}],
            columns=QUALITY_COLUMNS,
        )
        row["freshness_status"] = "INVALID"
        freshness.update(status="INVALID", message="source could not be parsed")
        return row, flags, freshness
    available_column = "release_date" if spec.release_aware and "release_date" in frame.columns else None
    try:
        view = filter_as_of(frame, as_of=as_of, observation_column=spec.date_column, available_at_column=available_column)
    except Exception as exc:
        flags = pd.DataFrame(
            [{"series_id": spec.series_id, "row_number": None, "date": None, "contract": None, "severity": "ERROR", "flag": "MALFORMED_SOURCE", "message": str(exc)}],
            columns=QUALITY_COLUMNS,
        )
        row["freshness_status"] = "INVALID"
        freshness.update(status="INVALID", message="date/as-of parsing failed")
        return row, flags, freshness
    flags = validate_generic(
        view,
        series_id=spec.series_id,
        date_column=spec.date_column,
        value_column=spec.value_column,
        available_at_column=available_column,
        as_of=as_of,
    )
    dates = pd.to_datetime(view[spec.date_column], errors="coerce")
    values = pd.to_numeric(view[spec.value_column], errors="coerce")
    latest = dates.max().date() if dates.notna().any() else None
    status, age, message = freshness_status(
        latest,
        as_of,
        spec.max_age_business_days,
        critical=spec.critical,
        available=True,
        valid=not has_errors(flags),
    )
    availability = spec.availability_status
    if spec.collection_mode in {"cboe_csv", "fred"} and status != "INVALID":
        availability = "AVAILABLE"
    row.update(
        start_date=dates.min().date().isoformat() if dates.notna().any() else "",
        end_date=latest.isoformat() if latest else "",
        n_obs=len(view),
        n_missing=int(values.isna().sum()),
        latest_date=latest.isoformat() if latest else "",
        freshness_status=status,
        availability_status=availability,
    )
    freshness.update(
        latest_date=latest.isoformat() if latest else "",
        age_business_days=age,
        status=status,
        message=message,
    )
    return row, flags, freshness


def _catalog_inventory_rows(
    config: Mapping[str, Any], *, exclude: set[str] | None = None
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    excluded = exclude or set()
    requirements = config.get("catalog_requirements", {})
    for group_name in ("mega_cap_equities", "semiconductors"):
        group = requirements.get(group_name, {})
        for symbol in group.get("symbols", []):
            if str(symbol) in excluded:
                continue
            rows.append(
                {
                    "series_id": symbol,
                    "name": f"{symbol} point-in-time market history",
                    "category": group_name,
                    "provider": "authoritative or adjusted public source to be approved",
                    "source_tier": "Tier 2 preferred; Tier 4 auxiliary",
                    "frequency": "D",
                    "start_date": "",
                    "end_date": "",
                    "n_obs": 0,
                    "n_missing": 0,
                    "latest_date": "",
                    "freshness_status": "BLOCKED",
                    "availability_status": group.get("availability_status", "EXTERNAL_REQUIRED"),
                    "critical": False,
                    "backtest_allowed": False,
                    "live_signal_allowed": False,
                    "release_aware": False,
                    "file_path": "",
                    "notes": group.get("notes", ""),
                }
            )
    central_path = ROOT / "data/catalog/inventory.csv"
    central = pd.read_csv(central_path, encoding="utf-8-sig") if central_path.exists() else pd.DataFrame()
    for group_name in ("reused_macro", "reused_cross_asset"):
        reused = requirements.get(group_name, {})
        for symbol in reused.get("symbols", []):
            if str(symbol) in excluded:
                continue
            match = central.loc[central["series_id"].astype(str).eq(str(symbol))] if not central.empty else pd.DataFrame()
            if match.empty:
                rows.append(
                    {
                        "series_id": symbol, "name": symbol, "category": group_name,
                        "provider": "repository catalog", "source_tier": "Tier 1/2" if group_name == "reused_macro" else "Tier 4",
                        "frequency": "", "start_date": "", "end_date": "", "n_obs": 0,
                        "n_missing": 0, "latest_date": "", "freshness_status": "MISSING",
                        "availability_status": "MISSING", "critical": False,
                        "backtest_allowed": group_name == "reused_macro", "live_signal_allowed": group_name == "reused_macro",
                        "release_aware": False, "file_path": "", "notes": f"Expected {group_name} series was not found in central catalog.",
                    }
                )
                continue
            item = match.iloc[-1]
            rows.append(
                {
                    "series_id": symbol,
                    "name": item.get("name", symbol),
                    "category": group_name,
                    "provider": item.get("source", "repository catalog"),
                    "source_tier": "Tier 1/2 existing" if group_name == "reused_macro" else "Tier 4 auxiliary",
                    "frequency": item.get("frequency", ""),
                    "start_date": item.get("start_date", ""),
                    "end_date": item.get("end_date", ""),
                    "n_obs": item.get("n_obs", 0),
                    "n_missing": item.get("n_missing", 0),
                    "latest_date": item.get("end_date", ""),
                    "freshness_status": "REUSED_CATALOG",
                    "availability_status": "AVAILABLE" if group_name == "reused_macro" else "AVAILABLE_BUT_INSUFFICIENT",
                    "critical": symbol in {"DGS10", "DFII10"},
                    "backtest_allowed": group_name == "reused_macro",
                    "live_signal_allowed": group_name == "reused_macro",
                    "release_aware": item.get("source") == "alfred",
                    "file_path": str(item.get("file_path", "")).replace("\\", "/"),
                    "notes": "Reused from central repository inventory; not duplicated into data/raw/nq. " + str(reused.get("notes", "")),
                }
            )
    return rows


def build_inventory(
    specs: Mapping[str, NQSourceSpec],
    config: Mapping[str, Any],
    *,
    as_of: date,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    rows: list[dict[str, object]] = []
    flags: list[pd.DataFrame] = []
    freshness: list[dict[str, object]] = []
    for spec in specs.values():
        row, source_flags, source_freshness = _summarize_spec(spec, as_of)
        rows.append(row)
        flags.append(source_flags)
        freshness.append(source_freshness)
    rows.extend(_catalog_inventory_rows(config, exclude=set(specs)))
    inventory = pd.DataFrame(rows, columns=INVENTORY_COLUMNS).sort_values(["category", "series_id"]).reset_index(drop=True)
    quality = pd.concat(flags, ignore_index=True) if flags else pd.DataFrame(columns=QUALITY_COLUMNS)
    return inventory, quality, pd.DataFrame(freshness)


def file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _git_value(*args: str) -> str:
    try:
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def _json_write(value: Any, path: Path) -> None:
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, default=str, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def run_collection(
    *,
    as_of: date,
    config_path: Path = DEFAULT_CONFIG,
    run_id: str | None = None,
) -> tuple[Path, pd.DataFrame]:
    if as_of > datetime.now(timezone.utc).date():
        raise ValueError("collection as-of cannot be in the future")
    specs, config = load_source_specs(config_path)
    cache_root = (ROOT / config["paths"]["cache_root"]).resolve()
    raw_root = (ROOT / config["paths"]["raw_root"]).resolve()
    processed_root = (ROOT / config["paths"]["processed_root"]).resolve()
    for path in (cache_root, raw_root, processed_root):
        path.mkdir(parents=True, exist_ok=True)
    identifier = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ_") + uuid4().hex[:8]
    if not identifier or any(not (character.isalnum() or character in "_-") for character in identifier):
        raise ValueError("run_id contains unsupported characters")
    run_dir = cache_root / "runs" / identifier
    run_dir.mkdir(parents=True, exist_ok=False)
    collected_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    source_status = collect_supported_sources(specs, as_of)
    inventory, quality, freshness = build_inventory(specs, config, as_of=as_of)
    inventory_path = (ROOT / config["paths"]["inventory"]).resolve()
    _atomic_csv(inventory, inventory_path)
    _atomic_csv(source_status, run_dir / "source_status.csv")
    _atomic_csv(freshness, run_dir / "data_freshness.csv")
    _atomic_csv(quality, run_dir / "quality_flags.csv")
    snapshot_dir = run_dir / "config_snapshot"
    snapshot_dir.mkdir()
    config_hashes: dict[str, str] = {}
    for source in sorted((ROOT / "config").glob("nq_*_v1.yaml")):
        destination = snapshot_dir / source.name
        shutil.copy2(source, destination)
        config_hashes[str(source.relative_to(ROOT))] = file_sha256(source)
    input_hashes = {
        str(spec.file_path.relative_to(ROOT)): file_sha256(spec.file_path)
        for spec in specs.values()
        if spec.file_path and spec.file_path.exists()
    }
    statuses = freshness["status"].value_counts(dropna=False).to_dict()
    manifest = {
        "schema_version": 1,
        "run_id": identifier,
        "requested_as_of": as_of.isoformat(),
        "effective_as_of": as_of.isoformat(),
        "collected_at": collected_at,
        "git_commit": _git_value("rev-parse", "HEAD"),
        "branch": _git_value("branch", "--show-current"),
        "config_hashes": config_hashes,
        "source_statuses": statuses,
        "input_hashes": input_hashes,
        "runtime_versions": {
            "python": platform.python_version(),
            "pandas": importlib.metadata.version("pandas"),
            "numpy": importlib.metadata.version("numpy"),
            "pyyaml": importlib.metadata.version("PyYAML"),
        },
        "scope": "Part 0 data infrastructure only; no signal, forecast, scenario, backtest, or strategy output",
    }
    _json_write(manifest, run_dir / "manifest.json")
    _json_write({"run_id": identifier}, cache_root / "latest.json")
    status_path = ROOT / "analysis/nq/status/latest_collection_summary.json"
    status_path.parent.mkdir(parents=True, exist_ok=True)
    _json_write(
        {
            "run_id": identifier,
            "as_of": as_of.isoformat(),
            "collected_at": collected_at,
            "branch": manifest["branch"],
            "freshness_statuses": statuses,
            "inventory_rows": len(inventory),
            "quality_flags": len(quality),
            "critical_blockers": inventory.loc[inventory["critical"] & ~inventory["freshness_status"].isin(["OK", "REUSED_CATALOG"]), "series_id"].tolist(),
            "directional_output_generated": False,
        },
        status_path,
    )
    return run_dir, inventory


def validate_inventory(inventory: pd.DataFrame) -> list[str]:
    problems: list[str] = []
    missing = sorted(set(INVENTORY_COLUMNS).difference(inventory.columns))
    if missing:
        return [f"inventory missing columns: {missing}"]
    duplicates = inventory.loc[inventory["series_id"].duplicated(keep=False), "series_id"].tolist()
    if duplicates:
        problems.append(f"duplicate inventory series_id values: {sorted(set(duplicates))}")
    forbidden = inventory.loc[
        inventory["series_id"].eq("NQ_CONTINUOUS_YAHOO")
        & (inventory["backtest_allowed"].astype(str).str.lower().eq("true") | inventory["live_signal_allowed"].astype(str).str.lower().eq("true"))
    ]
    if not forbidden.empty:
        problems.append("Yahoo NQ continuous auxiliary is incorrectly allowed for backtest/live signal")
    return problems
