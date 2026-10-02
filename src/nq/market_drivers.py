"""Governed NQ Part 3 Pass 1 market-driver and event input infrastructure."""

from __future__ import annotations

from datetime import date
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd
import yaml

from src.nq.events import EVENT_COLUMNS, EVENT_METRIC_COLUMNS, normalize_event, normalize_event_metric
from src.nq.live import FAST_MARKET_COLUMNS, FAST_MARKET_SCHEMA_VERSION
from src.nq.part2_audit import run_provider_health
from src.nq.providers.base import (
    HttpClient, ProviderError, atomic_csv, atomic_json, load_provider_environment,
    response_json, utc_now,
)
from src.nq.providers.yahoo_live import YahooAuxiliaryProvider


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config/nq_part3_v1.yaml"
REQUIRED_BASE = "f72cd840106d4c9b94bdca49f0ed5abf2745f8ab"
SOURCE_AUDIT_COLUMNS = [
    "series_id", "asset", "category", "feature_name", "provider", "source_role",
    "source_tier", "frequency", "observation_date", "available_at",
    "research_signal_date", "point_in_time_status", "historical_research_allowed",
    "current_dashboard_allowed", "live_signal_allowed", "freshness_status",
    "audit_status", "semantics", "source_limitations", "file_path",
]
FEATURE_COLUMNS = [
    "feature_id", "asset", "block", "feature_name", "input_series",
    "transformation", "horizon", "preregistered_role", "point_in_time_status",
    "historical_research_allowed", "current_dashboard_allowed", "source_limitations",
]
SNAPSHOT_COLUMNS = [
    "asset", "block", "feature", "value", "observation_date", "available_at",
    "provider", "source_role", "freshness_status", "point_in_time_status",
    "historical_research_allowed", "current_dashboard_allowed", "warning",
]
CROSS_ASSET_COLUMNS = [
    "series_id", "asset", "name", "category", "economic_rationale_category",
    "symbol", "frequency", "semantics", "provider", "source_role", "source_tier",
    "point_in_time_status", "historical_research_allowed", "current_dashboard_allowed",
    "live_signal_allowed", "exact_futures_pnl_allowed", "official_realtime_claim",
    "latest_observation_date", "freshness_status", "source_limitations", "file_path",
]
POSITIONING_COLUMNS = [
    "report_type", "asset", "feature", "as_of_date", "release_date", "available_at",
    "research_signal_date", "value", "unit", "point_in_time_status", "provider",
    "source_role", "freshness_status", "warning",
]
BREADTH_COLUMNS = [
    "dataset", "scope", "status", "historical_research_allowed",
    "current_dashboard_allowed", "cohort_definition", "warning",
]
EVENT_COVERAGE_COLUMNS = [
    "event_category", "event_type", "preferred_provider", "schema_ready", "event_count",
    "events_with_actuals", "events_with_consensus", "consensus_policy", "status", "notes",
]
OPERATIONAL_COLUMNS = [
    "provider", "series_id", "symbol", "observation_date", "value", "received_at",
    "freshness_status", "source_role", "provider_status", "error_classification",
]


class Part3Pass1Error(RuntimeError):
    """Pass 1 cannot proceed without weakening data governance."""


class ProviderSchemaError(ValueError):
    """An official provider response does not match a supported schema."""


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if config.get("schema_version") != 1 or config.get("part") != 3 or config.get("pass") != 1:
        raise Part3Pass1Error("Part 3 Pass 1 config must declare schema_version=1, part=3, pass=1")
    if config.get("required_base_commit") != REQUIRED_BASE:
        raise Part3Pass1Error("required frozen Part 2 base commit changed")
    governance = config["governance"]
    prohibited = (
        "predictive_research_performed", "scenarios_allowed",
        "directional_recommendations_allowed", "trade_plans_allowed", "composite_score_allowed",
    )
    if any(bool(governance[field]) for field in prohibited):
        raise Part3Pass1Error("Part 3 Pass 1 cannot enable predictions, scenarios, trades, or scores")
    return config


def next_eligible_signal_date(
    observation_date: Any,
    eligible_nq_dates: Iterable[Any] | None = None,
) -> pd.Timestamp:
    """Return the first NQ session strictly after a completed observation date."""

    observed = pd.Timestamp(observation_date).normalize()
    if eligible_nq_dates is not None:
        candidates = pd.DatetimeIndex(pd.to_datetime(list(eligible_nq_dates), errors="coerce")).dropna().normalize()
        later = candidates[candidates > observed]
        if len(later):
            return pd.Timestamp(later.min())
    return observed + pd.offsets.BDay(1)


def cftc_information_dates(row: Mapping[str, Any], eligible_nq_dates: Iterable[Any] | None = None) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Use CFTC publication date, never the Tuesday positions date, for availability."""

    release = pd.Timestamp(row["release_date"]).normalize()
    return release, next_eligible_signal_date(release, eligible_nq_dates)


def classify_realtime_status(
    *,
    requested_status: str,
    event_time: Any | None,
    received_at: Any | None,
    entitlement_verified: bool,
) -> str:
    """Prevent unsupported REALTIME_ENTITLED claims."""

    if requested_status == "REALTIME_ENTITLED" and not (
        entitlement_verified and event_time is not None and received_at is not None
    ):
        return "UNKNOWN"
    return requested_status


def parse_bls_release_payload(payload: Any) -> pd.DataFrame:
    """Parse the documented BLS v2 series envelope or fail explicitly."""

    if not isinstance(payload, Mapping) or payload.get("status") != "REQUEST_SUCCEEDED":
        raise ProviderSchemaError("unsupported BLS status envelope")
    results = payload.get("Results")
    series = results.get("series") if isinstance(results, Mapping) else None
    if not isinstance(series, list) or not series:
        raise ProviderSchemaError("BLS response has no Results.series observations")
    rows: list[dict[str, Any]] = []
    for item in series:
        if not isinstance(item, Mapping) or not str(item.get("seriesID", "")).strip():
            raise ProviderSchemaError("BLS series item has no seriesID")
        data = item.get("data")
        if not isinstance(data, list):
            raise ProviderSchemaError("BLS series data is not a list")
        for observation in data:
            if not isinstance(observation, Mapping) or not {"year", "period", "value"}.issubset(observation):
                raise ProviderSchemaError("BLS observation fields are unsupported")
            value = pd.to_numeric(observation["value"], errors="coerce")
            if pd.isna(value):
                raise ProviderSchemaError("BLS observation value is non-numeric")
            rows.append({
                "series_id": str(item["seriesID"]), "year": str(observation["year"]),
                "period": str(observation["period"]), "period_name": str(observation.get("periodName", "")),
                "value": float(value), "footnotes": observation.get("footnotes", []),
            })
    if not rows:
        raise ProviderSchemaError("BLS response contains no observations")
    return pd.DataFrame(rows)


def parse_census_release_payload(payload: Any, *, required_columns: Iterable[str]) -> pd.DataFrame:
    """Parse a Census header-plus-rows envelope with strict requested-column validation."""

    required = {str(column) for column in required_columns}
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[0], list):
        raise ProviderSchemaError("unsupported Census response envelope")
    header = [str(value) for value in payload[0]]
    if not required.issubset(header):
        raise ProviderSchemaError(f"Census response missing required columns: {sorted(required - set(header))}")
    if any(not isinstance(row, list) or len(row) != len(header) for row in payload[1:]):
        raise ProviderSchemaError("Census response rows do not match the header")
    return pd.DataFrame(payload[1:], columns=header)


def _provider_error_status(exc: Exception) -> str:
    if isinstance(exc, ProviderError):
        if exc.status_code in {401, 403}:
            return "AUTH_FAILED"
        if exc.status_code == 429:
            return "RATE_LIMITED"
    return "NETWORK_FAILED"


def _aggregate_refresh_status(rows: pd.DataFrame) -> str:
    if rows.empty:
        return "BLOCKED"
    statuses = set(rows["provider_status"].astype(str))
    if statuses == {"OK"}:
        return "OK"
    if "OK" in statuses:
        return "PARTIAL"
    if statuses == {"KEY_MISSING"}:
        return "KEY_MISSING"
    return "BLOCKED"


def refresh_current_inputs(
    config: Mapping[str, Any],
    *,
    as_of: date,
    received_at: str,
    client: HttpClient | None = None,
    yahoo_provider: YahooAuxiliaryProvider | None = None,
    environ: Mapping[str, str] | None = None,
    provider_health_runner: Any = run_provider_health,
) -> dict[str, Any]:
    """Exercise current providers and write only to the gitignored operational cache."""

    environment = os.environ if environ is None else environ
    http = client or HttpClient(attempts=2, timeout=20)
    cache_root = ROOT / config["paths"]["local_cache"]
    cache_root.mkdir(parents=True, exist_ok=True)
    fred_key = str(environment.get("FRED_API_KEY", "")).strip()
    fred_rows: list[dict[str, Any]] = []
    fred_series = [
        (series_id, spec) for series_id, spec in config["series"].items()
        if "FRED" in str(spec["provider"]).upper()
    ]
    symbol_overrides = {"VXN": "VXNCLS"}
    for series_id, spec in fred_series:
        base = {
            "provider": "FRED", "series_id": series_id, "symbol": symbol_overrides.get(series_id, series_id),
            "observation_date": "", "value": np.nan, "received_at": received_at,
            "freshness_status": "MISSING", "source_role": spec["source_role"],
            "provider_status": "KEY_MISSING" if not fred_key else "NETWORK_FAILED",
            "error_classification": "KEY_MISSING" if not fred_key else "",
        }
        if not fred_key:
            fred_rows.append(base)
            continue
        try:
            response = http.request(
                "GET", "https://api.stlouisfed.org/fred/series/observations",
                params={
                    "series_id": base["symbol"], "api_key": fred_key, "file_type": "json",
                    "sort_order": "desc", "limit": 10,
                    "observation_end": as_of.isoformat(),
                },
            )
            payload = response_json(response)
            observations = payload.get("observations") if isinstance(payload, Mapping) else None
            if not isinstance(observations, list):
                raise ProviderSchemaError("FRED response has no observations list")
            valid = [
                (pd.Timestamp(item.get("date")), pd.to_numeric(item.get("value"), errors="coerce"))
                for item in observations if isinstance(item, Mapping) and item.get("date")
            ]
            valid = [(observed, value) for observed, value in valid if pd.notna(observed) and pd.notna(value)]
            if not valid:
                raise ProviderSchemaError("FRED response has no numeric current observation")
            observed, value = max(valid, key=lambda item: item[0])
            base.update({
                "observation_date": observed.date().isoformat(), "value": float(value),
                "freshness_status": _freshness(observed, as_of, int(spec["max_age_days"])),
                "provider_status": "OK", "error_classification": "",
            })
        except ProviderSchemaError:
            base.update({"provider_status": "SCHEMA_CHANGED", "error_classification": "SCHEMA_CHANGED"})
        except Exception as exc:
            status = _provider_error_status(exc)
            base.update({"provider_status": status, "error_classification": status})
        fred_rows.append(base)
    fred_frame = pd.DataFrame(fred_rows, columns=OPERATIONAL_COLUMNS)
    atomic_csv(fred_frame, cache_root / "fred_current.csv")

    provider = yahoo_provider or YahooAuxiliaryProvider(poll_seconds=60)
    yahoo_rows: list[dict[str, Any]] = []
    yahoo_symbols = ["NQ=F", *[spec["symbol"] for spec in config["cross_assets"].values()]]
    for symbol in yahoo_symbols:
        base = {
            "provider": "Yahoo Finance", "series_id": f"YAHOO_CURRENT_{symbol}", "symbol": symbol,
            "observation_date": "", "value": np.nan, "received_at": received_at,
            "freshness_status": "MISSING", "source_role": "AUXILIARY",
            "provider_status": "NETWORK_FAILED", "error_classification": "",
        }
        try:
            quote = provider.poll(symbol, received_at=received_at)
            base.update({
                "observation_date": pd.Timestamp(quote["source_timestamp"]).date().isoformat(),
                "value": float(quote["price"]), "freshness_status": str(quote["freshness_status"]),
                "source_role": "AUXILIARY", "provider_status": "OK", "error_classification": "",
            })
        except Exception as exc:
            status = _provider_error_status(exc)
            base.update({
                "provider_status": status, "error_classification": status,
            })
        yahoo_rows.append(base)
    yahoo_frame = pd.DataFrame(yahoo_rows, columns=OPERATIONAL_COLUMNS)
    atomic_csv(yahoo_frame, cache_root / "yahoo_current_quotes.csv")

    health_environment = {
        name: str(environment.get(name, ""))
        for name in ("BLS_API_KEY", "CENSUS_API_KEY", "FINNHUB_API_KEY")
    }
    health = provider_health_runner(client=http, tested_at=received_at, environ=health_environment)
    selected_health = health.loc[health["provider"].isin(["BLS", "Census", "Finnhub"])].copy()
    atomic_csv(selected_health, cache_root / "provider_health.csv")
    health_status = dict(zip(selected_health["provider"], selected_health["connectivity_status"]))
    fred_status = _aggregate_refresh_status(fred_frame)
    yahoo_status = _aggregate_refresh_status(yahoo_frame)
    required_success = fred_status in {"OK", "PARTIAL"} and yahoo_status in {"OK", "PARTIAL"}
    combined = pd.concat([fred_frame, yahoo_frame], ignore_index=True)
    atomic_csv(combined, cache_root / "current_market_snapshot.csv")
    result = {
        "current_refresh_attempted": True,
        "fred_status": fred_status, "yahoo_refresh_status": yahoo_status,
        "bls_status": health_status.get("BLS", "NOT_REQUIRED_FOR_CURRENT_RUN"),
        "census_status": health_status.get("Census", "NOT_REQUIRED_FOR_CURRENT_RUN"),
        "finnhub_status": health_status.get("Finnhub", "UNKNOWN"),
        "required_refresh_success": required_success,
        "cache_directory": str(cache_root.relative_to(ROOT)) if cache_root.is_relative_to(ROOT) else str(cache_root),
        "received_at": received_at,
    }
    atomic_json(result, cache_root / "refresh_status.json")
    return result


def normalize_official_release(
    *,
    event_category: str,
    event_type: str,
    scheduled_at: str,
    provider: str,
    source_identifier: str,
    collected_at: str,
    metric_name: str,
    unit: str,
    actual: float | None,
    prior: float | None = None,
    consensus: float | None = None,
    consensus_approved: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build normalized event/metric rows while enforcing the consensus policy."""

    event = normalize_event(
        event_category=event_category, event_type=event_type,
        scheduled_date=pd.Timestamp(scheduled_at).date().isoformat(),
        time_precision="EXACT_TIME", scheduled_at=scheduled_at,
        source=provider, source_role="OFFICIAL_RELEASE",
        source_identifier=source_identifier, collected_at=collected_at,
        available_at=scheduled_at, quality_status="OK",
        notes="Official release; consensus is null unless supplied by an approved structured provider.",
    )
    metric = normalize_event_metric(
        event_id=event["event_id"], metric_name=metric_name, unit=unit,
        source=provider, available_at=scheduled_at, prior=prior, actual=actual,
        consensus=consensus, consensus_approved=consensus_approved,
    )
    return event, metric


def _read_observations(path: Path, *, value_column: str = "value") -> pd.DataFrame:
    frame = pd.read_csv(path, encoding="utf-8-sig")
    columns = {str(column).lower(): column for column in frame.columns}
    date_column = columns.get("date")
    selected_value = columns.get(value_column.lower())
    if date_column is None or selected_value is None:
        raise Part3Pass1Error(f"{path}: expected date/{value_column} columns")
    result = pd.DataFrame({
        "date": pd.to_datetime(frame[date_column], errors="coerce"),
        "value": pd.to_numeric(frame[selected_value], errors="coerce"),
    }).dropna().sort_values("date")
    if result.empty:
        raise Part3Pass1Error(f"{path}: no valid observations")
    return result


def _freshness(observation_date: Any, as_of: date, max_age_days: int) -> str:
    age = (pd.Timestamp(as_of) - pd.Timestamp(observation_date).normalize()).days
    return "OK" if 0 <= age <= max_age_days else "STALE"


def _series_audit(config: Mapping[str, Any], as_of: date) -> tuple[pd.DataFrame, pd.DataFrame]:
    audits: list[dict[str, Any]] = []
    snapshots: list[dict[str, Any]] = []
    for series_id, spec in config["series"].items():
        path = ROOT / spec["path"]
        base = {
            "series_id": series_id, "asset": spec["asset"], "category": spec["category"],
            "feature_name": spec["feature_name"], "provider": spec["provider"],
            "source_role": spec["source_role"], "source_tier": spec["source_tier"],
            "frequency": spec["frequency"], "semantics": spec["semantics"],
            "file_path": str(path.relative_to(ROOT)),
        }
        if not path.exists():
            audits.append({**base, "observation_date": "", "available_at": "", "research_signal_date": "",
                "point_in_time_status": "MISSING", "historical_research_allowed": False,
                "current_dashboard_allowed": False, "live_signal_allowed": False,
                "freshness_status": "MISSING", "audit_status": "MISSING",
                "source_limitations": "Configured repository source file is absent."})
            continue
        try:
            frame = _read_observations(path)
            frame = frame.loc[frame["date"].dt.date.le(as_of)]
            latest = frame.iloc[-1]
        except (Part3Pass1Error, IndexError):
            audits.append({**base, "observation_date": "", "available_at": "", "research_signal_date": "",
                "point_in_time_status": "INVALID", "historical_research_allowed": False,
                "current_dashboard_allowed": False, "live_signal_allowed": False,
                "freshness_status": "INVALID", "audit_status": "INVALID",
                "source_limitations": "Source file exists but has no valid as-of observation."})
            continue
        observed = pd.Timestamp(latest["date"]).normalize()
        freshness = _freshness(observed, as_of, int(spec["max_age_days"]))
        unclear = spec["pit_rule"] == "PUBLICATION_TIME_UNRESOLVED"
        available = "" if unclear else next_eligible_signal_date(observed).date().isoformat()
        pit_status = "PIT_UNCLEAR" if unclear else "PIT_SAFE_CONSERVATIVE_T_PLUS_1"
        limitations = (
            "Official observation is present, but repository metadata does not establish its public release timestamp."
            if unclear else "Completed observation is usable no earlier than the next eligible NQ session."
        )
        audit_status = "PIT_UNCLEAR" if unclear else freshness
        audits.append({
            **base, "observation_date": observed.date().isoformat(), "available_at": available,
            "research_signal_date": available, "point_in_time_status": pit_status,
            "historical_research_allowed": not unclear, "current_dashboard_allowed": True,
            "live_signal_allowed": False, "freshness_status": freshness,
            "audit_status": audit_status, "source_limitations": limitations,
        })
        snapshots.append({
            "asset": spec["asset"], "block": spec["category"], "feature": spec["feature_name"],
            "value": float(latest["value"]), "observation_date": observed.date().isoformat(),
            "available_at": available, "provider": spec["provider"], "source_role": spec["source_role"],
            "freshness_status": freshness, "point_in_time_status": pit_status,
            "historical_research_allowed": not unclear, "current_dashboard_allowed": True,
            "warning": limitations if unclear or freshness == "STALE" else "",
        })
    return pd.DataFrame(audits, columns=SOURCE_AUDIT_COLUMNS), pd.DataFrame(snapshots, columns=SNAPSHOT_COLUMNS)


def build_cross_asset_catalog(config: Mapping[str, Any], as_of: date) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    catalogs: list[dict[str, Any]] = []
    audits: list[dict[str, Any]] = []
    snapshots: list[dict[str, Any]] = []
    for asset, spec in config["cross_assets"].items():
        path = ROOT / spec["path"]
        latest_date = ""
        value = np.nan
        freshness = "MISSING"
        if path.exists():
            frame = _read_observations(path, value_column="Close")
            frame = frame.loc[frame["date"].dt.date.le(as_of)]
            if not frame.empty:
                latest = frame.iloc[-1]
                latest_date = pd.Timestamp(latest["date"]).date().isoformat()
                value = float(latest["value"])
                freshness = _freshness(latest["date"], as_of, 5)
        limitation = "Yahoo continuous futures/index proxy is auxiliary: not official CME settlement, exact roll return, exact futures P&L, or official realtime data."
        catalogs.append({
            "series_id": f"YAHOO_{asset}", "asset": asset, "name": spec["name"],
            "category": spec["category"], "economic_rationale_category": spec["category"],
            "symbol": spec["symbol"], "frequency": "D", "semantics": "unadjusted_continuous_close",
            "provider": "Yahoo Finance", "source_role": "AUXILIARY", "source_tier": "Tier 4",
            "point_in_time_status": "PIT_SAFE_CONSERVATIVE_T_PLUS_1",
            "historical_research_allowed": bool(latest_date), "current_dashboard_allowed": bool(latest_date),
            "live_signal_allowed": False, "exact_futures_pnl_allowed": False,
            "official_realtime_claim": False, "latest_observation_date": latest_date,
            "freshness_status": freshness, "source_limitations": limitation,
            "file_path": str(path.relative_to(ROOT)),
        })
        audits.append({
            "series_id": f"YAHOO_{asset}", "asset": asset, "category": "CROSS_ASSET",
            "feature_name": f"{asset.lower()}_close", "provider": "Yahoo Finance",
            "source_role": "AUXILIARY", "source_tier": "Tier 4", "frequency": "D",
            "observation_date": latest_date,
            "available_at": next_eligible_signal_date(latest_date).date().isoformat() if latest_date else "",
            "research_signal_date": next_eligible_signal_date(latest_date).date().isoformat() if latest_date else "",
            "point_in_time_status": "PIT_SAFE_CONSERVATIVE_T_PLUS_1" if latest_date else "MISSING",
            "historical_research_allowed": bool(latest_date), "current_dashboard_allowed": bool(latest_date),
            "live_signal_allowed": False, "freshness_status": freshness,
            "audit_status": "AUXILIARY" if latest_date else "MISSING", "semantics": "continuous_close",
            "source_limitations": limitation, "file_path": str(path.relative_to(ROOT)),
        })
        if latest_date:
            snapshots.append({
                "asset": asset, "block": "CROSS_ASSET", "feature": f"{asset.lower()}_close",
                "value": value, "observation_date": latest_date,
                "available_at": next_eligible_signal_date(latest_date).date().isoformat(),
                "provider": "Yahoo Finance", "source_role": "AUXILIARY",
                "freshness_status": freshness, "point_in_time_status": "PIT_SAFE_CONSERVATIVE_T_PLUS_1",
                "historical_research_allowed": True, "current_dashboard_allowed": True,
                "warning": limitation,
            })
    return (
        pd.DataFrame(catalogs, columns=CROSS_ASSET_COLUMNS),
        pd.DataFrame(audits, columns=SOURCE_AUDIT_COLUMNS),
        pd.DataFrame(snapshots, columns=SNAPSHOT_COLUMNS),
    )


def build_feature_catalog(config: Mapping[str, Any], source_audit: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    audit = source_audit.set_index("series_id")
    for series_id, spec in config["series"].items():
        status = audit.loc[series_id] if series_id in audit.index else None
        transformations = [("LEVEL", "LEVEL")]
        if spec["frequency"] == "D":
            transformations.extend((f"CHANGE_{h}D", f"{h}D") for h in (1, 5, 20))
        elif spec["frequency"] == "W":
            transformations.append(("CHANGE_1W", "1W"))
        for transformation, horizon in transformations:
            rows.append({
                "feature_id": f"{series_id.lower()}_{transformation.lower()}", "asset": "NQ",
                "block": spec["category"], "feature_name": spec["feature_name"],
                "input_series": series_id, "transformation": transformation, "horizon": horizon,
                "preregistered_role": "CANDIDATE_NOT_YET_TESTED",
                "point_in_time_status": status["point_in_time_status"] if status is not None else "MISSING",
                "historical_research_allowed": bool(status["historical_research_allowed"]) if status is not None else False,
                "current_dashboard_allowed": bool(status["current_dashboard_allowed"]) if status is not None else False,
                "source_limitations": status["source_limitations"] if status is not None else "Missing source audit.",
            })
    for asset in config["cross_assets"]:
        for horizon in (1, 5, 20):
            rows.append({
                "feature_id": f"{asset.lower()}_return_{horizon}d", "asset": "NQ", "block": "CROSS_ASSET",
                "feature_name": f"{asset.lower()}_return", "input_series": f"YAHOO_{asset}",
                "transformation": "PCT_RETURN", "horizon": f"{horizon}D",
                "preregistered_role": "CANDIDATE_NOT_YET_TESTED",
                "point_in_time_status": "PIT_SAFE_CONSERVATIVE_T_PLUS_1",
                "historical_research_allowed": True, "current_dashboard_allowed": True,
                "source_limitations": "Auxiliary continuous series; exact futures P&L and roll claims prohibited.",
            })
        rows.append({
            "feature_id": f"{asset.lower()}_realized_vol_20d", "asset": "NQ", "block": "CROSS_ASSET",
            "feature_name": f"{asset.lower()}_realized_volatility", "input_series": f"YAHOO_{asset}",
            "transformation": "ANNUALIZED_REALIZED_VOL", "horizon": "20D",
            "preregistered_role": "CANDIDATE_NOT_YET_TESTED",
            "point_in_time_status": "PIT_SAFE_CONSERVATIVE_T_PLUS_1",
            "historical_research_allowed": True, "current_dashboard_allowed": True,
            "source_limitations": "Auxiliary continuous series; roll discontinuities may contaminate volatility.",
        })
    rows.extend([
        {"feature_id": "vix_vxn_ratio", "asset": "NQ", "block": "VOLATILITY", "feature_name": "vix_vxn_ratio", "input_series": "VIX|VXN", "transformation": "RATIO", "horizon": "LEVEL", "preregistered_role": "CANDIDATE_NOT_YET_TESTED", "point_in_time_status": "PIT_SAFE_CONSERVATIVE_T_PLUS_1", "historical_research_allowed": True, "current_dashboard_allowed": True, "source_limitations": "Ratio is a hypothesis and has not been validated."},
        {"feature_id": "conventional_net_liquidity", "asset": "NQ", "block": "LIQUIDITY", "feature_name": "walcl_minus_tga_minus_rrp", "input_series": "WALCL|WTREGEN|RRPONTSYD", "transformation": "WALCL-WTREGEN-RRPONTSYD", "horizon": "LEVEL", "preregistered_role": "RESEARCH_HYPOTHESIS_ONLY", "point_in_time_status": "PIT_UNCLEAR", "historical_research_allowed": False, "current_dashboard_allowed": True, "source_limitations": "Component publication timing is unresolved; formula is not assumed predictive and components remain separate."},
    ])
    for feature in ("asset_manager_net", "leveraged_funds_net", "dealer_net", "open_interest", "net_pct_open_interest", "prior_only_percentile", "prior_only_zscore", "week_over_week_change", "legacy_noncommercial_net"):
        report = "LEGACY" if feature.startswith("legacy_") else "TFF"
        rows.append({
            "feature_id": f"cftc_nq_{feature}", "asset": "NQ", "block": "POSITIONING",
            "feature_name": feature, "input_series": f"CFTC_NQ_{report}",
            "transformation": "RELEASE_AWARE_PRIOR_ONLY" if "prior_only" in feature else "RELEASE_AWARE",
            "horizon": "W", "preregistered_role": "CANDIDATE_NOT_YET_TESTED",
            "point_in_time_status": "PIT_SAFE_RELEASE_DATE",
            "historical_research_allowed": True, "current_dashboard_allowed": True,
            "source_limitations": "TFF and Legacy taxonomies remain separate; Tuesday as-of date is never the availability date.",
        })
    return pd.DataFrame(rows, columns=FEATURE_COLUMNS)


def _latest_cftc_rows(path: Path, report_type: str, as_of: date) -> list[dict[str, Any]]:
    frame = pd.read_csv(path, encoding="utf-8-sig")
    frame["release_date"] = pd.to_datetime(frame["release_date"], errors="coerce")
    frame["as_of_date"] = pd.to_datetime(frame["as_of_date"], errors="coerce")
    frame = frame.loc[frame["release_date"].dt.date.le(as_of)].sort_values("release_date")
    if frame.empty:
        return []
    row = frame.iloc[-1]
    available, signal = cftc_information_dates(row)
    if report_type == "TFF":
        definitions = {
            "asset_manager_net": ("Asset_Mgr_Positions_Long_All", "Asset_Mgr_Positions_Short_All", "contracts"),
            "leveraged_funds_net": ("Lev_Money_Positions_Long_All", "Lev_Money_Positions_Short_All", "contracts"),
            "dealer_net": ("Dealer_Positions_Long_All", "Dealer_Positions_Short_All", "contracts"),
            "open_interest": ("Open_Interest_All", None, "contracts"),
        }
    else:
        definitions = {
            "legacy_noncommercial_net": ("Noncommercial Positions-Long (All)", "Noncommercial Positions-Short (All)", "contracts"),
            "open_interest": ("Open Interest (All)", None, "contracts"),
        }
    rows = []
    for feature, (long_column, short_column, unit) in definitions.items():
        long_value = pd.to_numeric(row.get(long_column), errors="coerce")
        short_value = pd.to_numeric(row.get(short_column), errors="coerce") if short_column else 0.0
        if pd.isna(long_value) or (short_column and pd.isna(short_value)):
            continue
        value = float(long_value - short_value) if short_column else float(long_value)
        rows.append({
            "report_type": report_type, "asset": "NQ", "feature": feature,
            "as_of_date": pd.Timestamp(row["as_of_date"]).date().isoformat(),
            "release_date": available.date().isoformat(), "available_at": available.date().isoformat(),
            "research_signal_date": signal.date().isoformat(), "value": value, "unit": unit,
            "point_in_time_status": "PIT_SAFE_RELEASE_DATE", "provider": "CFTC",
            "source_role": "OFFICIAL_POSITIONING", "freshness_status": _freshness(available, as_of, 14),
            "warning": "Availability uses release_date; report taxonomies must not be combined.",
        })
    return rows


def build_positioning_snapshot(config: Mapping[str, Any], as_of: date) -> pd.DataFrame:
    rows = _latest_cftc_rows(ROOT / config["positioning"]["tff_path"], "TFF", as_of)
    rows.extend(_latest_cftc_rows(ROOT / config["positioning"]["legacy_path"], "LEGACY", as_of))
    return pd.DataFrame(rows, columns=POSITIONING_COLUMNS)


def positioning_governance_rows(
    positioning: pd.DataFrame,
    config: Mapping[str, Any],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    audits: list[dict[str, Any]] = []
    snapshots: list[dict[str, Any]] = []
    for report_type, path_key in (("TFF", "tff_path"), ("LEGACY", "legacy_path")):
        selected = positioning.loc[positioning["report_type"].eq(report_type)]
        if selected.empty:
            continue
        first = selected.iloc[0]
        limitation = "CFTC report is release-aware; Tuesday as-of date is not availability, and TFF/Legacy definitions remain separate."
        audits.append({
            "series_id": f"CFTC_NQ_{report_type}", "asset": "NQ", "category": "POSITIONING",
            "feature_name": f"nq_{report_type.lower()}_positioning", "provider": "CFTC",
            "source_role": "OFFICIAL_POSITIONING", "source_tier": "Tier 1", "frequency": "W",
            "observation_date": first["as_of_date"], "available_at": first["available_at"],
            "research_signal_date": first["research_signal_date"],
            "point_in_time_status": "PIT_SAFE_RELEASE_DATE", "historical_research_allowed": True,
            "current_dashboard_allowed": True, "live_signal_allowed": False,
            "freshness_status": first["freshness_status"], "audit_status": first["freshness_status"],
            "semantics": "weekly_futures_positions", "source_limitations": limitation,
            "file_path": config["positioning"][path_key],
        })
    for row in positioning.to_dict("records"):
        snapshots.append({
            "asset": "NQ", "block": "POSITIONING",
            "feature": f"cftc_{str(row['report_type']).lower()}_{row['feature']}",
            "value": row["value"], "observation_date": row["as_of_date"],
            "available_at": row["available_at"], "provider": "CFTC",
            "source_role": "OFFICIAL_POSITIONING", "freshness_status": row["freshness_status"],
            "point_in_time_status": "PIT_SAFE_RELEASE_DATE", "historical_research_allowed": True,
            "current_dashboard_allowed": True, "warning": row["warning"],
        })
    return (
        pd.DataFrame(audits, columns=SOURCE_AUDIT_COLUMNS),
        pd.DataFrame(snapshots, columns=SNAPSHOT_COLUMNS),
    )


def build_breadth_status() -> pd.DataFrame:
    return pd.DataFrame([
        {"dataset": "historical_ndx_breadth", "scope": "HISTORICAL", "status": "DEFERRED_SURVIVORSHIP_RISK", "historical_research_allowed": False, "current_dashboard_allowed": False, "cohort_definition": "POINT_IN_TIME_MEMBERSHIP_REQUIRED", "warning": "Current QQQ proxy constituents cannot be applied backward."},
        {"dataset": "current_proxy_breadth", "scope": "CURRENT_ONLY", "status": "CURRENT_PROXY_BREADTH_SCHEMA_READY", "historical_research_allowed": False, "current_dashboard_allowed": True, "cohort_definition": "CURRENT_PROXY_BREADTH", "warning": "Current constituent price panel is not populated in this cloud run; no historical breadth claim."},
        {"dataset": "qqqe_equal_weight_proxy", "scope": "AUXILIARY_CURRENT", "status": "MISSING", "historical_research_allowed": False, "current_dashboard_allowed": True, "cohort_definition": "AUXILIARY_NOT_OFFICIAL_NDX_BREADTH", "warning": "QQQE is not collected and must never be called official NDX historical breadth."},
    ], columns=BREADTH_COLUMNS)


def build_event_coverage(config: Mapping[str, Any]) -> pd.DataFrame:
    events = pd.read_csv(ROOT / config["paths"]["event_table"], encoding="utf-8-sig")
    metrics = pd.read_csv(ROOT / config["paths"]["event_metrics"], encoding="utf-8-sig")
    if not set(EVENT_COLUMNS).issubset(events.columns) or not set(EVENT_METRIC_COLUMNS).issubset(metrics.columns):
        raise Part3Pass1Error("normalized Part 2 event schemas changed")
    provider_map = {
        "NFP": "BLS", "UNEMPLOYMENT_RATE": "BLS", "AVERAGE_HOURLY_EARNINGS": "BLS",
        "INITIAL_CLAIMS": "DOL/FRED", "CPI": "BLS", "CORE_CPI": "BLS", "PPI": "BLS",
        "CORE_PPI": "BLS", "PCE": "BEA", "CORE_PCE": "BEA", "GDP": "BEA",
        "RETAIL_SALES": "Census", "INDUSTRIAL_PRODUCTION": "Federal Reserve",
        "DURABLE_GOODS": "Census", "HOUSING_STARTS": "Census", "BUILDING_PERMITS": "Census",
        "ISM_MANUFACTURING": "ISM", "ISM_SERVICES": "ISM", "FOMC_DECISION": "Federal Reserve",
        "FOMC_MINUTES": "Federal Reserve", "EIA_CRUDE_INVENTORY": "EIA",
        "EIA_NATURAL_GAS_STORAGE": "EIA", "TREASURY_AUCTION": "U.S. Treasury",
        "EARNINGS_RELEASE": "Existing Part 2 providers",
    }
    metric_counts = metrics.groupby("event_id").agg(
        actual=("actual", lambda values: int(pd.to_numeric(values, errors="coerce").notna().any())),
        consensus=("consensus", lambda values: int(pd.to_numeric(values, errors="coerce").notna().any())),
    ) if not metrics.empty else pd.DataFrame(columns=["actual", "consensus"])
    rows = []
    for category, event_types in config["events"].items():
        for event_type in event_types:
            matching = events.loc[events["event_type"].eq(event_type)]
            ids = set(matching["event_id"])
            actuals = int(metric_counts.loc[metric_counts.index.isin(ids), "actual"].sum()) if ids else 0
            consensuses = int(metric_counts.loc[metric_counts.index.isin(ids), "consensus"].sum()) if ids else 0
            rows.append({
                "event_category": category, "event_type": event_type,
                "preferred_provider": provider_map[event_type], "schema_ready": True,
                "event_count": len(matching), "events_with_actuals": actuals,
                "events_with_consensus": consensuses,
                "consensus_policy": "NULL_UNLESS_APPROVED_STRUCTURED_PROVIDER",
                "status": "AVAILABLE" if len(matching) else "SCHEMA_READY_LOCAL_COLLECTION_REQUIRED",
                "notes": "Existing normalized earnings are preserved." if event_type == "EARNINGS_RELEASE" else "No consensus is fabricated; official schedule/actual collection remains provider-dependent.",
            })
    return pd.DataFrame(rows, columns=EVENT_COVERAGE_COLUMNS)


def block_status_counts(audit: pd.DataFrame) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {}
    for category, group in audit.groupby("category", sort=True):
        counts[str(category)] = {
            "ok_count": int(group["freshness_status"].eq("OK").sum()),
            "stale_count": int(group["freshness_status"].eq("STALE").sum()),
            "pit_unclear_count": int(group["point_in_time_status"].eq("PIT_UNCLEAR").sum()),
            "auxiliary_count": int(group["source_role"].eq("AUXILIARY").sum()),
            "missing_count": int(group["audit_status"].isin(["MISSING", "INVALID", "BLOCKED"]).sum()),
        }
    return counts


def historical_research_readiness(
    config: Mapping[str, Any],
    *,
    research_start: date = date(2009, 11, 1),
    research_end: date = date(2025, 12, 31),
) -> tuple[bool, dict[str, bool]]:
    """Check core historical coverage independently of current snapshot freshness."""

    checks: dict[str, bool] = {}
    for series_id in ("DGS2", "DGS10", "DFII10", "T10Y2Y", "VIX"):
        frame = _read_observations(ROOT / config["series"][series_id]["path"])
        checks[series_id] = bool(
            frame["date"].min().date() <= research_start
            and frame["date"].max().date() >= research_end
        )
    for asset in ("GC", "SI", "HG", "CL", "NG"):
        frame = _read_observations(ROOT / config["cross_assets"][asset]["path"], value_column="Close")
        checks[f"YAHOO_{asset}"] = bool(
            frame["date"].min().date() <= research_start
            and frame["date"].max().date() >= research_end
        )
    for report, path_key in (("CFTC_NQ_TFF", "tff_path"), ("CFTC_NQ_LEGACY", "legacy_path")):
        frame = pd.read_csv(ROOT / config["positioning"][path_key], encoding="utf-8-sig")
        releases = pd.to_datetime(frame["release_date"], errors="coerce").dropna()
        checks[report] = bool(
            not releases.empty
            and releases.min().date() <= research_start
            and releases.max().date() >= research_end
        )
    return all(checks.values()), checks


def current_operational_classification(
    *,
    source_audit: pd.DataFrame,
    refresh_result: Mapping[str, Any],
) -> tuple[bool, str]:
    if bool(refresh_result["current_refresh_attempted"]):
        if bool(refresh_result.get("required_refresh_success")):
            return True, "READY"
        statuses = {str(refresh_result.get("fred_status")), str(refresh_result.get("yahoo_refresh_status"))}
        if statuses.intersection({"OK", "PARTIAL"}):
            return False, "PARTIAL"
        return False, "BLOCKED"
    stale = int(source_audit["freshness_status"].eq("STALE").sum())
    usable = int(source_audit["freshness_status"].isin(["OK", "STALE"]).sum())
    if usable and stale:
        return False, "AVAILABLE_WITH_STALE_COMPONENTS"
    if usable:
        return True, "READY"
    return False, "BLOCKED"


def _file_hash(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _git(*args: str) -> str:
    try:
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def _relative(path: Path) -> str:
    return str(path.resolve().relative_to(ROOT)) if path.resolve().is_relative_to(ROOT) else str(path)


def _report(handoff: Mapping[str, Any]) -> str:
    return "\n".join([
        "# NQ Part 3 Pass 1 — Market-Driver Data Audit", "",
        "## Scope", "",
        "This pass builds governed market-driver, cross-asset, positioning, event, and live-data interfaces. It performs no predictive study, scenario analysis, score, recommendation, or trade plan.", "",
        "## Point-in-time policy", "",
        "Completed market observations from date T are first eligible on the next NQ session. CFTC availability uses `release_date`, never Tuesday `as_of_date`. Weekly series without defensible publication metadata are `PIT_UNCLEAR` and excluded from later formal inference until resolved.", "",
        "## Cross-asset governance", "",
        "GC, SI, HG, CL, NG, ES, RTY, ZN, ZT, and DXY are preregistered candidate inputs. Yahoo continuous histories are auxiliary and cannot support official settlement, exact roll, exact futures P&L, or official realtime claims.", "",
        "## Breadth", "",
        "Historical NDX breadth remains `DEFERRED_SURVIVORSHIP_RISK`. Current proxy breadth is a current-dashboard-only schema and cannot be applied backward.", "",
        "## Events and consensus", "",
        "The existing deterministic Part 2 earnings event table is preserved. Official macro event schemas are ready, but their historical/current collection is not implemented by this runner. Consensus remains null unless an approved structured provider supplies a PIT-available value; surprise is not calculated otherwise.", "",
        "## Provider state", "",
        f"BLS: `{handoff['bls_status']}`. Census: `{handoff['census_status']}`. These official response parsers fail explicitly on unsupported envelopes, and an audit-only run does not claim unobserved connectivity.", "",
        "## Live-ready architecture", "",
        "Fast-market schema v2 includes event and receipt timestamps, bid/ask, volume, delay, freshness, and entitlement fields. Realtime status requires entitlement and timestamp evidence. Finnhub remains UNKNOWN, Yahoo AUXILIARY polling, and CQG INTERFACE_ONLY.", "",
        "## Refresh design", "",
        "The provider-neutral contract supports FAST MARKET, SLOW DATA, and dependency-driven STATE/MODEL loops. `--refresh-current` loads `.env` through the secret-safe provider utility, exercises FRED/Yahoo and minimal BLS/Census/Finnhub health paths, and writes only to `data/update_cache/nq/part3/`. The final design does not require a manual refresh button.", "",
        "## Handoff", "",
        f"Historical research ready: `{str(handoff['historical_research_ready']).lower()}`. Current operational status: `{handoff['current_operational_status']}`. Ready for Part 3 Pass 2: `{str(handoff['ready_for_part3_pass2']).lower()}`. Predictive research performed: `false`.", "",
    ])


def run_part3_pass1(
    *,
    config_path: Path = DEFAULT_CONFIG,
    as_of: date | None = None,
    timestamp: str | None = None,
    refresh_current: bool = False,
    client: HttpClient | None = None,
    yahoo_provider: YahooAuxiliaryProvider | None = None,
    environ: Mapping[str, str] | None = None,
    provider_health_runner: Any = run_provider_health,
) -> dict[str, Any]:
    config = load_config(config_path)
    run_date = as_of or date.fromisoformat(str(config["as_of"]))
    now = timestamp or utc_now()
    output_dir = ROOT / config["paths"]["output_directory"]
    report_path = ROOT / config["paths"]["report"]
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)

    part2_handoff = json.loads((ROOT / config["paths"]["part2_handoff"]).read_text(encoding="utf-8"))
    if not part2_handoff.get("ready_for_part3") or part2_handoff.get("fdr_significant_count") != 0:
        raise Part3Pass1Error("frozen Part 2 handoff is not the required no-significant-standalone state")

    source_audit, current_snapshot = _series_audit(config, run_date)
    cross_assets, cross_audit, cross_snapshot = build_cross_asset_catalog(config, run_date)
    source_audit = pd.concat([source_audit, cross_audit], ignore_index=True)[SOURCE_AUDIT_COLUMNS]
    current_snapshot = pd.concat([current_snapshot, cross_snapshot], ignore_index=True)[SNAPSHOT_COLUMNS]
    positioning = build_positioning_snapshot(config, run_date)
    positioning_audit, positioning_snapshot = positioning_governance_rows(positioning, config)
    source_audit = pd.concat([source_audit, positioning_audit], ignore_index=True)[SOURCE_AUDIT_COLUMNS]
    current_snapshot = pd.concat([current_snapshot, positioning_snapshot], ignore_index=True)[SNAPSHOT_COLUMNS]
    feature_catalog = build_feature_catalog(config, source_audit)
    breadth = build_breadth_status()
    event_coverage = build_event_coverage(config)

    refresh_result: dict[str, Any] = {
        "current_refresh_attempted": False,
        "fred_status": "NOT_TESTED_THIS_RUN",
        "yahoo_refresh_status": "NOT_TESTED_THIS_RUN",
        "bls_status": "PARSER_READY_NOT_TESTED_THIS_RUN",
        "census_status": "PARSER_READY_NOT_TESTED_THIS_RUN",
        "finnhub_status": "REST_NOT_TESTED_THIS_RUN",
        "required_refresh_success": False,
        "cache_directory": config["paths"]["local_cache"],
        "received_at": now,
    }
    if refresh_current:
        load_provider_environment()
        refresh_result = refresh_current_inputs(
            config, as_of=run_date, received_at=now, client=client,
            yahoo_provider=yahoo_provider, environ=environ,
            provider_health_runner=provider_health_runner,
        )
    current_operational_ready, current_operational_status = current_operational_classification(
        source_audit=source_audit, refresh_result=refresh_result,
    )
    status_counts = block_status_counts(source_audit)
    historical_ready, historical_coverage = historical_research_readiness(config)

    live_status = {
        "schema_version": FAST_MARKET_SCHEMA_VERSION,
        "quote_bar_schema": FAST_MARKET_COLUMNS,
        "Finnhub": {"status": refresh_result["finnhub_status"], "entitlement_status": "UNKNOWN", "realtime_claim": False},
        "Yahoo": {"status": "AUXILIARY", "refresh_status": refresh_result["yahoo_refresh_status"], "mode": "POLLING_ONLY", "official_realtime_claim": False},
        "CQG": {"status": "INTERFACE_ONLY", "credentials_configured": False, "endpoints_configured": False},
        "refresh_loops": config["live"]["refresh_loops"],
        "manual_refresh_required_for_final_design": False,
        "current_refresh_attempted": refresh_result["current_refresh_attempted"],
        "current_operational_status": current_operational_status,
        "as_of": run_date.isoformat(), "generated_at": now,
    }
    frames = {
        "part3_source_audit.csv": source_audit,
        "part3_feature_catalog.csv": feature_catalog,
        "part3_current_market_snapshot.csv": current_snapshot,
        "part3_cross_asset_catalog.csv": cross_assets,
        "part3_positioning_snapshot.csv": positioning,
        "part3_breadth_status.csv": breadth,
        "part3_event_coverage.csv": event_coverage,
    }
    for name, frame in frames.items():
        atomic_csv(frame, output_dir / name)
    live_path = output_dir / "part3_live_provider_status.json"
    atomic_json(live_status, live_path)

    historical_features = feature_catalog.loc[feature_catalog["historical_research_allowed"], "feature_id"].tolist()
    unclear_features = feature_catalog.loc[feature_catalog["point_in_time_status"].eq("PIT_UNCLEAR"), "feature_id"].tolist()
    current_only = feature_catalog.loc[~feature_catalog["historical_research_allowed"] & feature_catalog["current_dashboard_allowed"], "feature_id"].tolist()
    auxiliary = cross_assets["series_id"].tolist()
    available_event_categories = event_coverage.loc[event_coverage["event_count"].gt(0), "event_category"].drop_duplicates().tolist()
    event_actuals = int(event_coverage["events_with_actuals"].sum())
    event_consensus = int(event_coverage["events_with_consensus"].sum())
    cross_required = {"GC", "SI", "HG", "CL", "NG"}
    cross_ready = cross_required.issubset(set(cross_assets.loc[cross_assets["historical_research_allowed"], "asset"]))
    ready = bool(historical_ready and historical_features and cross_ready and not positioning.empty)
    local_rerun_required = not bool(
        refresh_result["current_refresh_attempted"] and refresh_result["required_refresh_success"]
    )
    handoff = {
        "part": 3, "pass": 1, "status": "COMPLETE_WITH_EXPLICIT_LIMITATIONS", "as_of": now,
        "frozen_part2_commit": config["frozen_part2_commit"],
        "available_blocks": ["RATES", "REAL_RATES", "INFLATION_COMPENSATION", "LIQUIDITY", "FINANCIAL_CONDITIONS", "CREDIT", "VOLATILITY", "POSITIONING", "CROSS_ASSET", "EVENT_SCHEMA", "LIVE_SCHEMA"],
        "blocked_blocks": ["HISTORICAL_NDX_BREADTH", "LICENSED_REALTIME_FUTURES", "FED_FUTURES_EXPECTATIONS"],
        "rates_status": "HISTORICAL_RESEARCH_AVAILABLE" if historical_ready else "HISTORICAL_RESEARCH_INCOMPLETE",
        "liquidity_status": "HISTORICAL_RESEARCH_AVAILABLE_WITH_PIT_UNCLEAR_COMPONENTS",
        "financial_conditions_status": "HISTORICAL_RESEARCH_AVAILABLE_WITH_PIT_UNCLEAR_COMPONENTS",
        "volatility_status": "HISTORICAL_RESEARCH_AVAILABLE" if historical_ready else "HISTORICAL_RESEARCH_INCOMPLETE",
        "positioning_status": "HISTORICAL_RESEARCH_AVAILABLE_RELEASE_AWARE" if not positioning.empty else "MISSING",
        "breadth_status": "DEFERRED_SURVIVORSHIP_RISK",
        "cross_asset_status": "AUXILIARY_RESEARCH_READY" if cross_ready else "INCOMPLETE",
        "event_calendar_status": "SCHEMA_READY_PART2_EARNINGS_PRESERVED",
        "live_schema_status": "PROVIDER_NEUTRAL_SCHEMA_READY",
        "historical_research_ready": historical_ready,
        "historical_research_sample_start": "2009-11-01",
        "historical_research_sample_end": "2025-12-31",
        "historical_core_coverage": historical_coverage,
        "current_operational_ready": current_operational_ready,
        "current_operational_status": current_operational_status,
        "current_refresh_attempted": refresh_result["current_refresh_attempted"],
        "current_provider_status": {
            "FRED": refresh_result["fred_status"],
            "Yahoo": refresh_result["yahoo_refresh_status"],
        },
        "block_status_counts": status_counts,
        "usable_historical_features": historical_features,
        "pit_unclear_features": unclear_features,
        "current_only_features": current_only,
        "auxiliary_features": auxiliary,
        "cross_asset_universe": cross_assets["asset"].tolist(),
        "cross_asset_research_ready": cross_ready,
        "historical_breadth_status": "DEFERRED_SURVIVORSHIP_RISK",
        "current_proxy_breadth_status": "SCHEMA_READY_CURRENT_ONLY_LOCAL_PRICES_REQUIRED",
        "event_categories_available": available_event_categories,
        "event_schema_ready": True,
        "event_collection_status": "PART2_EARNINGS_ONLY_OFFICIAL_MACRO_COLLECTION_NOT_IMPLEMENTED",
        "event_categories_with_data": available_event_categories,
        "events_with_actuals": event_actuals,
        "events_with_consensus": event_consensus,
        "consensus_policy": "NULL_UNLESS_APPROVED_STRUCTURED_PROVIDER",
        "bls_status": refresh_result["bls_status"],
        "census_status": refresh_result["census_status"],
        "finnhub_status": refresh_result["finnhub_status"],
        "finnhub_entitlement_status": "UNKNOWN",
        "yahoo_status": (
            f"AUXILIARY_POLLING_{refresh_result['yahoo_refresh_status']}"
            if refresh_result["current_refresh_attempted"] else "AUXILIARY_POLLING_NOT_TESTED_THIS_RUN"
        ),
        "cqg_status": "INTERFACE_ONLY",
        "live_quote_schema_ready": True,
        "manual_refresh_required_for_final_design": False,
        "2026_outcomes_used_for_inference": False,
        "predictive_research_performed": False,
        "scenario_generated": False,
        "directional_recommendation_generated": False,
        "trade_plan_generated": False,
        "composite_market_driver_score_generated": False,
        "local_rerun_required": local_rerun_required,
        "local_rerun_reason": (
            "Run with --refresh-current to validate current FRED/Yahoo inputs and optional provider health."
            if not refresh_result["current_refresh_attempted"]
            else "Required current FRED/Yahoo refresh did not complete successfully."
            if local_rerun_required else ""
        ),
        "ready_for_part3_pass2": ready,
        "ready_for_part4": False,
        "ready_for_part5_integration": False,
    }
    handoff_path = output_dir / "part3_pass1_handoff.json"
    atomic_json(handoff, handoff_path)
    report_path.write_text(_report(handoff), encoding="utf-8")
    output_paths = [output_dir / name for name in frames] + [live_path, handoff_path, report_path]
    input_paths = [
        ROOT / config["paths"]["event_table"], ROOT / config["paths"]["event_metrics"],
        ROOT / config["paths"]["earnings_calendar"], ROOT / config["paths"]["part2_handoff"],
    ]
    manifest = {
        "part": 3, "pass": 1, "branch": _git("branch", "--show-current"),
        "git_commit_at_run": _git("rev-parse", "HEAD"), "run_timestamp": now,
        "required_base_commit": REQUIRED_BASE, "config_hash": _file_hash(config_path),
        "current_refresh_requested": refresh_current,
        "current_refresh_attempted": refresh_result["current_refresh_attempted"],
        "input_hashes": {_relative(path): _file_hash(path) for path in input_paths},
        "output_hashes": {_relative(path): _file_hash(path) for path in output_paths},
        "python_version": platform.python_version(),
        "package_versions": {name: importlib.metadata.version(name) for name in ("pandas", "numpy", "PyYAML")},
        "predictive_research_performed": False, "random_seeds": {},
        "tracked_output_max_bytes": max(path.stat().st_size for path in output_paths),
    }
    manifest_path = output_dir / "part3_pass1_manifest.json"
    atomic_json(manifest, manifest_path)
    return {
        "handoff": handoff, "manifest": manifest, "frames": frames,
        "live_status": live_status, "refresh_result": refresh_result,
        "report_path": report_path, "manifest_path": manifest_path,
    }
