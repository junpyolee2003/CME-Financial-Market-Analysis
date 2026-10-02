"""NQ Part 3 Pass 2 market-driver and cross-asset relationship research."""

from __future__ import annotations

from datetime import date
from hashlib import sha256
import importlib.metadata
import json
from pathlib import Path
import platform
import subprocess
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd
import statsmodels.api as sm
import yaml

from src.nq.macro_relationship import benjamini_hochberg
from src.nq.market_drivers import parse_bls_release_payload, parse_census_release_payload
from src.nq.providers.base import atomic_csv, atomic_json, utc_now


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config/nq_part3_pass2_v1.yaml"
REQUIRED_HEAD = "063d341c820d0a07b21fc5da1776f52572cf4042"
P_VALUE_FLOOR = np.finfo(float).tiny
PRIMARY_HORIZONS = (5, 10)
ALL_HORIZONS = (1, 3, 5, 10, 20)
PRIMARY_FEATURE_IDS = (
    "dgs2_change_5d", "dgs10_change_5d", "dfii10_change_5d", "t10y2y_change_5d",
    "t10yie_change_5d", "rrpontsyd_change_5d", "baa10y_change_5d",
    "bamlh0a0hym2_change_5d", "vxn_change_5d", "move_change_5d", "vix_vxn_ratio",
    "cftc_nq_net_pct_open_interest", "cftc_nq_prior_only_zscore",
    "cftc_nq_week_over_week_change", "gc_return_5d", "si_return_5d", "hg_return_5d",
    "cl_return_5d", "ng_return_5d", "es_return_5d", "rty_return_5d", "zn_return_5d",
    "zt_return_5d", "dxy_return_5d",
)
CROSS_FEATURE_IDS = (
    "gc_return_5d", "si_return_5d", "hg_return_5d", "cl_return_5d", "ng_return_5d",
    "es_return_5d", "rty_return_5d", "zn_return_5d", "zt_return_5d", "dxy_return_5d",
)
SHARED_FACTOR_FEATURES = ("gc_return_5d", "si_return_5d", "hg_return_5d", "cl_return_5d", "ng_return_5d")
FIXED_SHARED_FACTOR_CONTROLS = ("dfii10_change_5d", "dxy_return_5d", "es_return_5d")

FEATURE_COLUMNS = [
    "feature_id", "family", "source", "symbol", "information_date", "raw_feature_value",
    "research_feature_value", "normalization_history_n", "normalization_center",
    "normalization_scale", "normalization_scale_method", "unclipped_z", "clipped_z",
    "normalization_clipped", "prior_quintile", "quality_flag", "source_role",
    "source_return_roll_suspect", "source_volume_roll_suspect",
    "valid_for_exact_futures_pnl",
]
PANEL_COLUMNS = FEATURE_COLUMNS + [
    "horizon_days", "entry_date", "exit_date", "entry_close", "exit_close",
    "forward_return", "maximum_adverse_excursion", "maximum_favorable_excursion",
    "return_roll_suspect", "volume_roll_suspect", "outcome_valid",
]
RELATIONSHIP_COLUMNS = [
    "feature_id", "family", "horizon_days", "n", "unique_signal_years",
    "pearson_correlation", "spearman_correlation", "coefficient", "coefficient_bps",
    "standard_error", "t_stat", "p_value", "neg_log10_p_value", "hac_maxlags",
    "model_status", "reliable_sample", "sample_status", "evidence_role",
    "global_q_value", "within_family_q_value", "global_fdr_significant",
]


class Part3Pass2Error(RuntimeError):
    """Part 3 Pass 2 cannot proceed without violating preregistered governance."""


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if config.get("schema_version") != 1 or config.get("part") != 3 or config.get("pass") != 2:
        raise Part3Pass2Error("config must declare schema_version=1, part=3, pass=2")
    if config.get("required_head") != REQUIRED_HEAD:
        raise Part3Pass2Error("required Part 3 Pass 1 correction head changed")
    ids = tuple(item["feature_id"] for item in config["primary_features"])
    if ids != PRIMARY_FEATURE_IDS:
        raise Part3Pass2Error("primary feature family or ordering changed")
    if tuple(config["price"]["primary_horizons"]) != PRIMARY_HORIZONS:
        raise Part3Pass2Error("only 5D and 10D may be primary horizons")
    if str(config["research_sample"]["end"]) != "2025-12-31":
        raise Part3Pass2Error("research end must remain 2025-12-31")
    if any(bool(value) for value in config["scope"].values()):
        raise Part3Pass2Error("Part 3 Pass 2 scope cannot enable Part 4, models, scores, scenarios, or trades")
    return config


def _read_series(path: Path, value_column: str = "value") -> pd.DataFrame:
    frame = pd.read_csv(path, encoding="utf-8-sig")
    lower = {str(column).lower(): column for column in frame.columns}
    if "date" not in lower or value_column.lower() not in lower:
        raise Part3Pass2Error(f"{path}: missing date/{value_column}")
    result = pd.DataFrame({
        "date": pd.to_datetime(frame[lower["date"]], errors="coerce"),
        "value": pd.to_numeric(frame[lower[value_column.lower()]], errors="coerce"),
    }).dropna().sort_values("date").drop_duplicates("date", keep="last")
    if result.empty:
        raise Part3Pass2Error(f"{path}: no valid data")
    return result


def robust_prior_only_normalize(
    frame: pd.DataFrame,
    *,
    minimum_prior_history: int,
    relative_scale_floor: float = 1.0e-8,
    clip_limit: float = 10.0,
) -> pd.DataFrame:
    """Normalize with expanding strictly-prior median/MAD and IQR fallback."""

    result = frame.sort_values("information_date").reset_index(drop=True).copy()
    for column, default in (
        ("research_feature_value", np.nan), ("normalization_history_n", 0),
        ("normalization_center", np.nan), ("normalization_scale", np.nan),
        ("normalization_scale_method", "UNAVAILABLE"), ("unclipped_z", np.nan),
        ("clipped_z", np.nan), ("normalization_clipped", False),
        ("prior_quintile", pd.NA), ("quality_flag", ""),
    ):
        result[column] = default
    raw_values = result["raw_feature_value"].astype(float).to_numpy()
    prior = result["raw_feature_value"].astype(float).shift(1)
    centers = prior.expanding(min_periods=minimum_prior_history).median().to_numpy()
    prior_quantiles = {
        quantile: prior.expanding(min_periods=minimum_prior_history).quantile(quantile).to_numpy()
        for quantile in (0.2, 0.4, 0.6, 0.8)
    }
    for index in result.index:
        value = raw_values[index]
        n = index
        result.at[index, "normalization_history_n"] = n
        if n < minimum_prior_history:
            result.at[index, "quality_flag"] = "INSUFFICIENT_NORMALIZATION_HISTORY"
            continue
        values = raw_values[:index]
        center = float(centers[index])
        scale = float(1.4826 * np.median(np.abs(values - center)))
        floor = float(relative_scale_floor * max(1.0, float(np.median(np.abs(values)))))
        method = "MAD_X_1.4826"
        if not np.isfinite(scale) or scale < floor:
            q25, q75 = np.quantile(values, [0.25, 0.75])
            scale = float((q75 - q25) / 1.349)
            method = "IQR_DIV_1.349_FALLBACK"
        result.at[index, "normalization_center"] = center
        result.at[index, "normalization_scale"] = scale if np.isfinite(scale) else np.nan
        result.at[index, "normalization_scale_method"] = method
        if not np.isfinite(scale) or scale < floor:
            result.at[index, "normalization_scale_method"] = "INSUFFICIENT_ROBUST_VARIATION"
            result.at[index, "quality_flag"] = "INSUFFICIENT_ROBUST_VARIATION"
            continue
        z_value = (value - center) / scale
        clipped = float(np.clip(z_value, -clip_limit, clip_limit))
        result.at[index, "unclipped_z"] = z_value
        result.at[index, "clipped_z"] = clipped
        result.at[index, "research_feature_value"] = clipped
        was_clipped = not np.isclose(z_value, clipped)
        result.at[index, "normalization_clipped"] = was_clipped
        result.at[index, "quality_flag"] = "ROBUST_Z_CLIPPED_FOR_INFERENCE" if was_clipped else "OK"
        q20, q40, q60, q80 = (prior_quantiles[q][index] for q in (0.2, 0.4, 0.6, 0.8))
        result.at[index, "prior_quintile"] = int(np.searchsorted([q20, q40, q60, q80], value, side="right") + 1)
    return result


def _suspect_dates(path: Path, symbol: str) -> set[pd.Timestamp]:
    frame = pd.read_csv(path, encoding="utf-8-sig")
    return set(pd.to_datetime(frame.loc[frame["ticker"].eq(symbol), "date"], errors="coerce").dropna().dt.normalize())


def _flag_source_rolls(
    dates: pd.Series,
    *,
    lookback: int,
    return_dates: set[pd.Timestamp],
    volume_dates: set[pd.Timestamp],
) -> tuple[list[bool], list[bool]]:
    values = pd.to_datetime(dates).reset_index(drop=True)
    return_flags: list[bool] = []
    volume_flags: list[bool] = []
    for index in range(len(values)):
        window = set(values.iloc[max(0, index - lookback) : index + 1].dt.normalize())
        return_flags.append(bool(window & return_dates))
        volume_flags.append(bool(window & volume_dates))
    return return_flags, volume_flags


def build_primary_features(
    config: Mapping[str, Any],
    *,
    research_start: date,
    research_end: date,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows: list[pd.DataFrame] = []
    coverage: list[dict[str, Any]] = []
    return_path = ROOT / config["roll_sensitivity"]["return_suspects"]
    volume_path = ROOT / config["roll_sensitivity"]["volume_suspects"]
    for spec in config["primary_features"]:
        feature_id = spec["feature_id"]
        if spec["kind"] == "cftc_ambiguous":
            coverage.append({
                "feature_id": feature_id, "family": spec["family"], "availability_status": "PRIMARY_UNAVAILABLE",
                "unavailable_reason": "Ambiguous CFTC category definition; no silent substitution permitted.",
                "raw_observation_count": 0, "normalized_observation_count": 0,
                "research_observation_count": 0, "first_information_date": "", "last_information_date": "",
                "point_in_time_status": "PIT_SAFE_RELEASE_DATE_DEFINITION_AMBIGUOUS",
            })
            continue
        if spec["kind"] == "ratio":
            left = _read_series(ROOT / spec["path"]).rename(columns={"value": "left"})
            right = _read_series(ROOT / spec["secondary_path"]).rename(columns={"value": "right"})
            raw = left.merge(right, on="date", how="inner")
            raw["raw_feature_value"] = raw["left"] / raw["right"].replace(0, np.nan)
            symbol = "VIX/VXN"
            source_role = "OFFICIAL_INDEX_REDISTRIBUTION"
            source_return, source_volume = [False] * len(raw), [False] * len(raw)
        else:
            value_column = "Close" if spec["kind"] == "cross_return" else "value"
            raw = _read_series(ROOT / spec["path"], value_column=value_column)
            raw["raw_feature_value"] = raw["value"].pct_change(5) if spec["kind"] == "cross_return" else raw["value"].diff(5)
            symbol = str(spec.get("symbol", spec["source"]))
            source_role = "AUXILIARY" if spec["kind"] == "cross_return" else "OFFICIAL_MARKET_OBSERVATION"
            if spec["kind"] == "cross_return":
                source_return, source_volume = _flag_source_rolls(
                    raw["date"], lookback=5,
                    return_dates=_suspect_dates(return_path, symbol),
                    volume_dates=_suspect_dates(volume_path, symbol),
                )
            else:
                source_return, source_volume = [False] * len(raw), [False] * len(raw)
        raw = raw.assign(
            feature_id=feature_id, family=spec["family"], source=spec["source"], symbol=symbol,
            information_date=pd.to_datetime(raw["date"]).dt.normalize(), source_role=source_role,
            source_return_roll_suspect=source_return, source_volume_roll_suspect=source_volume,
            valid_for_exact_futures_pnl=False,
        ).dropna(subset=["raw_feature_value"])
        normalized = robust_prior_only_normalize(
            raw[[
                "feature_id", "family", "source", "symbol", "information_date", "raw_feature_value",
                "source_role", "source_return_roll_suspect", "source_volume_roll_suspect",
                "valid_for_exact_futures_pnl",
            ]],
            minimum_prior_history=int(config["normalization"]["daily_minimum_prior_history"]),
            relative_scale_floor=float(config["normalization"]["relative_scale_floor"]),
            clip_limit=float(config["normalization"]["clip_limit"]),
        )
        research = normalized.loc[
            normalized["information_date"].dt.date.between(research_start, research_end)
        ].copy()
        rows.append(research[FEATURE_COLUMNS])
        coverage.append({
            "feature_id": feature_id, "family": spec["family"], "availability_status": "AVAILABLE",
            "unavailable_reason": "", "raw_observation_count": len(normalized),
            "normalized_observation_count": int(normalized["research_feature_value"].notna().sum()),
            "research_observation_count": len(research),
            "first_information_date": research["information_date"].min() if not research.empty else "",
            "last_information_date": research["information_date"].max() if not research.empty else "",
            "point_in_time_status": "PIT_SAFE_CONSERVATIVE_T_PLUS_1",
        })
    features = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=FEATURE_COLUMNS)
    return features, pd.DataFrame(coverage)


def attach_nq_outcomes(
    features: pd.DataFrame,
    prices: pd.DataFrame,
    *,
    research_end: date,
    return_suspects: set[pd.Timestamp],
    volume_suspects: set[pd.Timestamp],
) -> pd.DataFrame:
    price = prices.copy()
    price["date"] = pd.to_datetime(price["date"], errors="coerce").dt.normalize()
    price["Close"] = pd.to_numeric(price["Close"], errors="coerce")
    price = price.dropna(subset=["date", "Close"]).loc[lambda x: x["date"].dt.date.le(research_end)]
    price = price.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
    dates = pd.DatetimeIndex(price["date"])
    rows: list[dict[str, Any]] = []
    for feature in features.to_dict("records"):
        information_date = pd.Timestamp(feature["information_date"]).normalize()
        entry_position = int(dates.searchsorted(information_date, side="right"))
        for horizon in ALL_HORIZONS:
            exit_position = entry_position + horizon
            valid = entry_position < len(price) and exit_position < len(price)
            if valid:
                entry_date = dates[entry_position]
                exit_date = dates[exit_position]
                valid = exit_date.date() <= research_end
            else:
                entry_date = exit_date = pd.NaT
            entry_close = float(price.iloc[entry_position]["Close"]) if entry_position < len(price) else np.nan
            exit_close = float(price.iloc[exit_position]["Close"]) if valid else np.nan
            path = price.iloc[entry_position + 1 : exit_position + 1]["Close"].astype(float) if valid else pd.Series(dtype=float)
            path_returns = path / entry_close - 1.0 if valid and entry_close > 0 else pd.Series(dtype=float)
            outcome_dates = set(dates[entry_position : exit_position + 1].normalize()) if valid else set()
            rows.append({
                **feature, "horizon_days": horizon, "entry_date": entry_date,
                "exit_date": exit_date if valid else pd.NaT, "entry_close": entry_close,
                "exit_close": exit_close, "forward_return": exit_close / entry_close - 1.0 if valid and entry_close > 0 else np.nan,
                "maximum_adverse_excursion": float(min(0.0, path_returns.min())) if not path_returns.empty else np.nan,
                "maximum_favorable_excursion": float(max(0.0, path_returns.max())) if not path_returns.empty else np.nan,
                "return_roll_suspect": bool(outcome_dates & return_suspects),
                "volume_roll_suspect": bool(outcome_dates & volume_suspects),
                "outcome_valid": bool(valid),
            })
    panel = pd.DataFrame(rows, columns=PANEL_COLUMNS)
    if not panel.empty and pd.to_datetime(panel["exit_date"], errors="coerce").dt.year.eq(2026).any():
        raise Part3Pass2Error("2026 outcomes leaked into inference")
    return panel


def _hac_fit(sample: pd.DataFrame, horizon: int, controls: Iterable[str] | None = None) -> dict[str, Any]:
    columns = ["research_feature_value", *(controls or [])]
    valid = sample.dropna(subset=[*columns, "forward_return"])
    if len(valid) < 3 or valid["research_feature_value"].nunique() < 2:
        return {
            "coefficient": np.nan, "coefficient_bps": np.nan, "standard_error": np.nan,
            "t_stat": np.nan, "p_value": np.nan, "neg_log10_p_value": np.nan,
            "hac_maxlags": horizon, "model_status": "NOT_ESTIMABLE",
        }
    design = sm.add_constant(valid[columns].astype(float), has_constant="add")
    try:
        model = sm.OLS(valid["forward_return"].astype(float), design).fit(
            cov_type="HAC", cov_kwds={"maxlags": int(horizon)}
        )
        coefficient = float(model.params["research_feature_value"])
        p_value = max(float(model.pvalues["research_feature_value"]), P_VALUE_FLOOR)
        return {
            "coefficient": coefficient, "coefficient_bps": coefficient * 10000.0,
            "standard_error": float(model.bse["research_feature_value"]),
            "t_stat": float(model.tvalues["research_feature_value"]), "p_value": p_value,
            "neg_log10_p_value": float(-np.log10(p_value)), "hac_maxlags": int(horizon),
            "model_status": "OK",
        }
    except (ValueError, np.linalg.LinAlgError, ZeroDivisionError):
        return {
            "coefficient": np.nan, "coefficient_bps": np.nan, "standard_error": np.nan,
            "t_stat": np.nan, "p_value": np.nan, "neg_log10_p_value": np.nan,
            "hac_maxlags": horizon, "model_status": "HAC_FAILED",
        }


def primary_relationships(
    panel: pd.DataFrame,
    coverage: pd.DataFrame,
    config: Mapping[str, Any],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    availability = coverage.set_index("feature_id")["availability_status"].to_dict()
    family_lookup = {item["feature_id"]: item["family"] for item in config["primary_features"]}
    rows: list[dict[str, Any]] = []
    for feature_id in PRIMARY_FEATURE_IDS:
        for horizon in PRIMARY_HORIZONS:
            if availability.get(feature_id) != "AVAILABLE":
                rows.append({
                    "feature_id": feature_id, "family": family_lookup[feature_id],
                    "horizon_days": horizon, "n": 0, "unique_signal_years": 0,
                    "pearson_correlation": np.nan, "spearman_correlation": np.nan,
                    "coefficient": np.nan, "coefficient_bps": np.nan, "standard_error": np.nan,
                    "t_stat": np.nan, "p_value": np.nan, "neg_log10_p_value": np.nan,
                    "hac_maxlags": horizon, "model_status": "PRIMARY_UNAVAILABLE",
                    "reliable_sample": False, "sample_status": "PRIMARY_UNAVAILABLE",
                    "evidence_role": "PRIMARY_CONFIRMATORY", "global_q_value": np.nan,
                    "within_family_q_value": np.nan, "global_fdr_significant": False,
                })
                continue
            sample = panel.loc[
                panel["feature_id"].eq(feature_id) & panel["horizon_days"].eq(horizon)
            ].dropna(subset=["research_feature_value", "forward_return"])
            n = len(sample)
            years = pd.to_datetime(sample["information_date"]).dt.year.nunique()
            minimum_n = int(config["inference"]["daily_minimum_n"])
            reliable_threshold = n >= minimum_n and years >= int(config["inference"]["minimum_unique_signal_years"])
            fit = _hac_fit(sample, horizon)
            reliable = bool(reliable_threshold and fit["model_status"] == "OK")
            rows.append({
                "feature_id": feature_id, "family": family_lookup[feature_id],
                "horizon_days": horizon, "n": n, "unique_signal_years": years,
                "pearson_correlation": sample["research_feature_value"].corr(sample["forward_return"], method="pearson") if n >= 2 else np.nan,
                "spearman_correlation": sample["research_feature_value"].corr(sample["forward_return"], method="spearman") if n >= 2 else np.nan,
                **fit, "reliable_sample": reliable,
                "sample_status": "OK" if reliable else "LOW_SAMPLE" if fit["model_status"] == "OK" else "UNRELIABLE",
                "evidence_role": "PRIMARY_CONFIRMATORY", "global_q_value": np.nan,
                "within_family_q_value": np.nan, "global_fdr_significant": False,
            })
    relationships = pd.DataFrame(rows, columns=RELATIONSHIP_COLUMNS)
    reliable_mask = relationships["reliable_sample"].astype(bool) & relationships["p_value"].notna()
    if reliable_mask.any():
        relationships.loc[reliable_mask, "global_q_value"] = np.maximum(
            benjamini_hochberg(relationships.loc[reliable_mask, "p_value"]), P_VALUE_FLOOR
        )
        for _, indices in relationships.loc[reliable_mask].groupby("family").groups.items():
            relationships.loc[indices, "within_family_q_value"] = np.maximum(
                benjamini_hochberg(relationships.loc[indices, "p_value"]), P_VALUE_FLOOR
            )
    alpha = float(config["inference"]["global_fdr_alpha"])
    relationships["global_fdr_significant"] = (
        relationships["reliable_sample"].astype(bool) & relationships["global_q_value"].le(alpha)
    )
    fdr = relationships[[
        "feature_id", "family", "horizon_days", "n", "unique_signal_years", "p_value",
        "neg_log10_p_value", "global_q_value", "within_family_q_value", "reliable_sample",
        "global_fdr_significant",
    ]].copy()
    fdr.insert(0, "global_test_family", "ALL_AVAILABLE_PREREGISTERED_PRIMARY_FEATURES_X_5D_10D")
    fdr["within_family_q_value_diagnostic_only"] = True
    return relationships, fdr


def feature_value_diagnostics(features: pd.DataFrame, coverage: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for item in coverage.to_dict("records"):
        values = pd.to_numeric(
            features.loc[features["feature_id"].eq(item["feature_id"]), "raw_feature_value"], errors="coerce"
        ).dropna()
        rows.append({
            "feature_id": item["feature_id"], "availability_status": item["availability_status"],
            "n": len(values), "median": values.median() if len(values) else np.nan,
            "p01": values.quantile(0.01) if len(values) else np.nan,
            "p05": values.quantile(0.05) if len(values) else np.nan,
            "p95": values.quantile(0.95) if len(values) else np.nan,
            "p99": values.quantile(0.99) if len(values) else np.nan,
            "min": values.min() if len(values) else np.nan, "max": values.max() if len(values) else np.nan,
            "normalization_clipped_count": int(features.loc[features["feature_id"].eq(item["feature_id"]), "normalization_clipped"].astype(bool).sum()),
            "diagnostic_only": True,
        })
    return pd.DataFrame(rows)


def quintile_summary(panel: pd.DataFrame, minimum_per_quintile: int = 25) -> pd.DataFrame:
    rows = []
    for (feature_id, horizon), sample in panel.dropna(subset=["prior_quintile", "forward_return"]).groupby(["feature_id", "horizon_days"], sort=True):
        groups = sample.groupby("prior_quintile")["forward_return"]
        counts = groups.size()
        valid = bool(all(counts.get(value, 0) >= minimum_per_quintile for value in (1, 5)))
        q1 = sample.loc[sample["prior_quintile"].eq(1), "forward_return"]
        q5 = sample.loc[sample["prior_quintile"].eq(5), "forward_return"]
        rows.append({
            "feature_id": feature_id, "horizon_days": int(horizon),
            "q1_n": len(q1), "q1_mean_return": q1.mean() if valid else np.nan,
            "q1_median_return": q1.median() if valid else np.nan,
            "q1_positive_rate": q1.gt(0).mean() if valid else np.nan,
            "q5_n": len(q5), "q5_mean_return": q5.mean() if valid else np.nan,
            "q5_median_return": q5.median() if valid else np.nan,
            "q5_positive_rate": q5.gt(0).mean() if valid else np.nan,
            "q5_minus_q1_mean_return": q5.mean() - q1.mean() if valid else np.nan,
            "q5_minus_q1_median_return": q5.median() - q1.median() if valid else np.nan,
            "status": "DIAGNOSTIC_OK" if valid else "LOW_QUINTILE_SAMPLE",
            "evidence_role": "SECONDARY_DIAGNOSTIC",
        })
    return pd.DataFrame(rows)


def rolling_stability(panel: pd.DataFrame, config: Mapping[str, Any]) -> pd.DataFrame:
    rows = []
    start = pd.Timestamp(config["research_sample"]["start"])
    end_date = pd.Timestamp(config["research_sample"]["end"])
    window_months = int(config["stability"]["window_months"])
    step_months = int(config["stability"]["step_months"])
    minimum_n = int(config["stability"]["minimum_window_n"])
    windows: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    cursor = start
    while cursor <= end_date:
        window_end = min(cursor + pd.DateOffset(months=window_months) - pd.offsets.Day(1), end_date)
        if window_end - cursor >= pd.Timedelta(days=365 * 4):
            windows.append((cursor, window_end))
        cursor += pd.DateOffset(months=step_months)
    for feature_id in PRIMARY_FEATURE_IDS:
        for horizon in PRIMARY_HORIZONS:
            valid_windows = []
            for window_start, window_end in windows:
                sample = panel.loc[
                    panel["feature_id"].eq(feature_id) & panel["horizon_days"].eq(horizon)
                    & pd.to_datetime(panel["information_date"]).between(window_start, window_end)
                ].dropna(subset=["research_feature_value", "forward_return"])
                if len(sample) < minimum_n:
                    continue
                fit = _hac_fit(sample, horizon)
                if fit["model_status"] == "OK":
                    valid_windows.append(fit["coefficient"])
            positive = sum(value > 0 for value in valid_windows)
            negative = sum(value < 0 for value in valid_windows)
            agreement = max(positive, negative) / len(valid_windows) if valid_windows else np.nan
            stable = bool(
                len(valid_windows) >= int(config["stability"]["minimum_valid_windows"])
                and agreement >= float(config["stability"]["directional_agreement_threshold"])
            )
            rows.append({
                "feature_id": feature_id, "horizon_days": horizon,
                "valid_window_count": len(valid_windows), "positive_window_count": positive,
                "negative_window_count": negative, "median_coefficient": np.median(valid_windows) if valid_windows else np.nan,
                "min_coefficient": np.min(valid_windows) if valid_windows else np.nan,
                "max_coefficient": np.max(valid_windows) if valid_windows else np.nan,
                "sign_agreement_rate": agreement, "stable_direction": stable,
                "stability_status": "STABLE" if stable else "STABILITY_WARNING",
            })
    return pd.DataFrame(rows)


def roll_sensitivity(panel: pd.DataFrame, relationships: pd.DataFrame, material_change: float) -> pd.DataFrame:
    rows = []
    primary_lookup = relationships.set_index(["feature_id", "horizon_days"])["coefficient"].to_dict()
    for feature_id in PRIMARY_FEATURE_IDS:
        for horizon in PRIMARY_HORIZONS:
            group = panel.loc[panel["feature_id"].eq(feature_id) & panel["horizon_days"].eq(horizon)]
            masks = {
                "ALL": pd.Series(True, index=group.index),
                "EXCLUDE_RETURN_SUSPECTS": ~group["return_roll_suspect"].astype(bool),
                "EXCLUDE_RETURN_OR_VOLUME_SUSPECTS": ~(group["return_roll_suspect"].astype(bool) | group["volume_roll_suspect"].astype(bool)),
                "EXCLUDE_ANY_NQ_OR_SOURCE_SUSPECTS": ~(
                    group["return_roll_suspect"].astype(bool) | group["volume_roll_suspect"].astype(bool)
                    | group["source_return_roll_suspect"].astype(bool) | group["source_volume_roll_suspect"].astype(bool)
                ),
            }
            base = primary_lookup.get((feature_id, horizon), np.nan)
            for sample_name, mask in masks.items():
                sample = group.loc[mask]
                fit = _hac_fit(sample, horizon)
                coefficient = fit["coefficient"]
                change = coefficient - base if np.isfinite(coefficient) and np.isfinite(base) else np.nan
                sign_changed = bool(np.isfinite(coefficient) and np.isfinite(base) and np.sign(coefficient) != np.sign(base))
                rows.append({
                    "feature_id": feature_id, "horizon_days": horizon, "sample": sample_name,
                    "n": int(sample.dropna(subset=["research_feature_value", "forward_return"]).shape[0]),
                    "coefficient": coefficient, "all_coefficient": base,
                    "coefficient_change_vs_all": change, "sign_changed": sign_changed,
                    "material_change": bool(sample_name != "ALL" and (sign_changed or (np.isfinite(change) and abs(change) >= material_change))),
                    "source_roll_flags_included": feature_id in CROSS_FEATURE_IDS,
                    "yahoo_continuous_roll_clean_claim": False,
                })
    return pd.DataFrame(rows)


def regime_conditioned_summary(panel: pd.DataFrame, config: Mapping[str, Any]) -> pd.DataFrame:
    regimes = pd.read_csv(ROOT / config["regime"]["path"], encoding="utf-8-sig")
    regimes["month"] = pd.to_datetime(regimes["date"]).dt.to_period("M")
    regime_map = regimes.set_index("month")["regime"].to_dict()
    selected = panel.loc[panel["horizon_days"].isin(PRIMARY_HORIZONS)].copy()
    selected["regime"] = pd.to_datetime(selected["information_date"]).dt.to_period("M").map(regime_map)
    rows = []
    minimum_n = int(config["regime"]["minimum_n"])
    for (feature_id, horizon, regime), sample in selected.dropna(subset=["regime"]).groupby(["feature_id", "horizon_days", "regime"], sort=True):
        valid = sample.dropna(subset=["research_feature_value", "forward_return"])
        fit = _hac_fit(valid, int(horizon)) if len(valid) >= minimum_n else {"coefficient": np.nan}
        rows.append({
            "feature_id": feature_id, "horizon_days": int(horizon), "regime": regime,
            "n": len(valid), "coefficient": fit["coefficient"],
            "pearson_correlation": valid["research_feature_value"].corr(valid["forward_return"]) if len(valid) >= 2 else np.nan,
            "sample_status": "DESCRIPTIVE_OK" if len(valid) >= minimum_n else "LOW_SAMPLE",
            "evidence_role": "SECONDARY_DIAGNOSTIC", "fdr_family": "NONE_DESCRIPTIVE_ONLY",
        })
    return pd.DataFrame(rows)


def _daily_return_frame(config: Mapping[str, Any], research_end: date) -> pd.DataFrame:
    nq = _read_series(ROOT / config["price"]["path"], value_column="Close").rename(columns={"value": "NQ"})
    combined = nq[["date", "NQ"]].copy()
    for spec in config["primary_features"]:
        if spec["feature_id"] not in CROSS_FEATURE_IDS:
            continue
        asset = spec["source"]
        series = _read_series(ROOT / spec["path"], value_column="Close").rename(columns={"value": asset})
        combined = combined.merge(series[["date", asset]], on="date", how="outer")
    combined = combined.sort_values("date").loc[lambda x: x["date"].dt.date.le(research_end)]
    return pd.DataFrame({"date": combined["date"], **{
        column: pd.to_numeric(combined[column], errors="coerce").pct_change(fill_method=None)
        for column in combined.columns if column != "date"
    }})


def cross_asset_rolling_correlations(config: Mapping[str, Any], research_end: date) -> tuple[pd.DataFrame, pd.DataFrame]:
    returns = _daily_return_frame(config, research_end)
    rows = []
    cache_rows = []
    for asset in ("GC", "SI", "HG", "CL", "NG", "ES", "RTY", "ZN", "ZT", "DXY"):
        for window in (20, 60, 120):
            correlation = returns["NQ"].rolling(window, min_periods=window).corr(returns[asset])
            valid = correlation.dropna()
            rows.append({
                "asset": asset, "window_days": window, "n_windows": len(valid),
                "first_date": returns.loc[valid.index, "date"].min() if len(valid) else pd.NaT,
                "last_date": returns.loc[valid.index, "date"].max() if len(valid) else pd.NaT,
                "latest_correlation": valid.iloc[-1] if len(valid) else np.nan,
                "median_correlation": valid.median() if len(valid) else np.nan,
                "p05_correlation": valid.quantile(0.05) if len(valid) else np.nan,
                "p95_correlation": valid.quantile(0.95) if len(valid) else np.nan,
                "trailing_data_only": True, "evidence_role": "SECONDARY_DIAGNOSTIC",
            })
            cache_rows.extend(
                {"date": returns.at[index, "date"], "asset": asset, "window_days": window, "correlation": value}
                for index, value in valid.items()
            )
    return pd.DataFrame(rows), pd.DataFrame(cache_rows)


def cross_asset_lead_lag(config: Mapping[str, Any], research_end: date) -> pd.DataFrame:
    returns = _daily_return_frame(config, research_end).set_index("date")
    nq_prices = _read_series(ROOT / config["price"]["path"], value_column="Close").set_index("date")["value"]
    nq_prices = nq_prices.loc[nq_prices.index.date <= research_end]
    rows = []
    for asset in ("GC", "SI", "HG", "CL", "NG", "ES", "RTY", "ZN", "ZT", "DXY"):
        for lag in (1, 3, 5):
            lagged = returns[asset].shift(lag)
            for horizon in PRIMARY_HORIZONS:
                # Date-T market information cannot use the T close as entry.
                target = nq_prices.shift(-(horizon + 1)) / nq_prices.shift(-1) - 1.0
                sample = pd.concat([lagged.rename("research_feature_value"), target.rename("forward_return")], axis=1).dropna()
                sample = sample.loc[(sample.index.date >= date(2009, 11, 1)) & (sample.index.date <= research_end)]
                fit = _hac_fit(sample, horizon)
                rows.append({
                    "asset": asset, "lag_days": lag, "horizon_days": horizon, "n": len(sample),
                    **fit, "evidence_role": "EXPLORATORY_CROSS_ASSET_FAMILY",
                    "exploratory_q_value": np.nan, "exploratory_fdr_significant": False,
                })
    result = pd.DataFrame(rows)
    valid = result["p_value"].notna()
    result.loc[valid, "exploratory_q_value"] = np.maximum(
        benjamini_hochberg(result.loc[valid, "p_value"]), P_VALUE_FLOOR
    )
    result["exploratory_fdr_significant"] = result["exploratory_q_value"].le(0.05)
    return result


def cross_asset_divergence(config: Mapping[str, Any], research_end: date) -> pd.DataFrame:
    returns = _daily_return_frame(config, research_end).set_index("date")
    momentum = (1.0 + returns).rolling(20, min_periods=20).apply(np.prod, raw=True) - 1.0
    rows = []
    nq_center = momentum["NQ"].rolling(252, min_periods=126).median().shift(1)
    nq_scale = momentum["NQ"].rolling(252, min_periods=126).std(ddof=1).shift(1)
    nq_z = (momentum["NQ"] - nq_center) / nq_scale.replace(0, np.nan)
    for asset in ("GC", "SI", "HG", "CL", "NG", "ES", "RTY", "ZN", "ZT", "DXY"):
        center = momentum[asset].rolling(252, min_periods=126).median().shift(1)
        scale = momentum[asset].rolling(252, min_periods=126).std(ddof=1).shift(1)
        asset_z = (momentum[asset] - center) / scale.replace(0, np.nan)
        divergence = (nq_z - asset_z).dropna()
        material = divergence.abs().ge(2.0)
        rows.append({
            "asset": asset, "n": len(divergence), "material_divergence_count": int(material.sum()),
            "material_divergence_rate": material.mean() if len(material) else np.nan,
            "latest_divergence": divergence.iloc[-1] if len(divergence) else np.nan,
            "maximum_absolute_divergence": divergence.abs().max() if len(divergence) else np.nan,
            "threshold_absolute_z_difference": 2.0, "evidence_role": "SECONDARY_DIAGNOSTIC_NO_TRADING_RULE",
        })
    return pd.DataFrame(rows)


def shared_factor_sensitivity(panel: pd.DataFrame, relationships: pd.DataFrame) -> pd.DataFrame:
    wide = panel.loc[panel["horizon_days"].isin(PRIMARY_HORIZONS)].pivot_table(
        index=["information_date", "horizon_days"], columns="feature_id",
        values=["research_feature_value", "forward_return"], aggfunc="first",
    )
    rows = []
    raw_lookup = relationships.set_index(["feature_id", "horizon_days"])["coefficient"].to_dict()
    for feature_id in SHARED_FACTOR_FEATURES:
        for horizon in PRIMARY_HORIZONS:
            try:
                frame = pd.DataFrame({
                    "research_feature_value": wide.loc[(slice(None), horizon), ("research_feature_value", feature_id)].to_numpy(),
                    "forward_return": wide.loc[(slice(None), horizon), ("forward_return", feature_id)].to_numpy(),
                    **{
                        control: wide.loc[(slice(None), horizon), ("research_feature_value", control)].to_numpy()
                        for control in FIXED_SHARED_FACTOR_CONTROLS
                    },
                })
            except KeyError:
                frame = pd.DataFrame()
            fit = _hac_fit(frame, horizon, FIXED_SHARED_FACTOR_CONTROLS) if not frame.empty else {"coefficient": np.nan, "model_status": "NOT_ESTIMABLE"}
            raw = raw_lookup.get((feature_id, horizon), np.nan)
            controlled = fit["coefficient"]
            rows.append({
                "feature_id": feature_id, "horizon_days": horizon,
                "fixed_controls": "|".join(FIXED_SHARED_FACTOR_CONTROLS),
                "automated_feature_selection_performed": False, "n": len(frame.dropna()) if not frame.empty else 0,
                "raw_association_coefficient": raw, "controlled_association_coefficient": controlled,
                "sign_preserved": bool(np.isfinite(raw) and np.isfinite(controlled) and np.sign(raw) == np.sign(controlled)),
                "magnitude_change": controlled - raw if np.isfinite(raw) and np.isfinite(controlled) else np.nan,
                "status": fit.get("model_status", "NOT_ESTIMABLE"),
                "evidence_role": "SHARED_FACTOR_SENSITIVITY_ONLY_NOT_CAUSAL",
            })
    return pd.DataFrame(rows)


def event_research_outputs(config: Mapping[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    event_types = [
        ("BLS", "CPI"), ("BLS", "CORE_CPI"), ("BLS", "PPI"), ("BLS", "NFP"),
        ("BLS", "UNEMPLOYMENT_RATE"), ("BLS", "AVERAGE_HOURLY_EARNINGS"),
        ("BEA", "GDP"), ("BEA", "PCE"), ("BEA", "CORE_PCE"),
        ("Federal Reserve", "FOMC_DECISION"), ("Federal Reserve", "FOMC_MINUTES"),
        ("EIA", "EIA_CRUDE_INVENTORY"), ("EIA", "EIA_NATURAL_GAS_STORAGE"),
        ("Census", "RETAIL_SALES"), ("Census", "DURABLE_GOODS"),
        ("Census", "HOUSING_STARTS"), ("Census", "BUILDING_PERMITS"),
        ("Federal Reserve", "INDUSTRIAL_PRODUCTION"), ("ISM", "ISM_MANUFACTURING"),
        ("ISM", "ISM_SERVICES"),
    ]
    coverage = pd.DataFrame([
        {
            "provider": provider, "event_type": event_type, "schema_ready": True,
            "validated_event_count": 0, "events_with_actuals": 0, "events_with_consensus": 0,
            "availability_status": "DEFERRED_RELEASE_TIMESTAMP_UNAVAILABLE",
            "consensus_policy": "NULL_UNLESS_APPROVED_STRUCTURED_PIT_PROVIDER",
            "notes": "A statistical value series is not treated as an event history without defensible public release availability.",
        }
        for provider, event_type in event_types
    ])
    reactions = pd.DataFrame(columns=[
        "event_type", "n", "mean_event_reaction", "median_event_reaction",
        "mean_forward_return_1d", "mean_forward_return_3d", "mean_forward_return_5d",
        "mean_forward_return_10d", "mean_forward_return_20d", "timing_precision",
        "surprise_research_performed",
    ])
    status = pd.DataFrame([
        {"component": "normalized_event_schema", "status": "READY", "details": "Part 2 earnings rows remain unchanged."},
        {"component": "official_macro_event_history", "status": "DEFERRED_RELEASE_TIMESTAMP_UNAVAILABLE", "details": "No historical release timestamp is guessed from value-series dates."},
        {"component": "event_reaction_research", "status": "DEFERRED_RELEASE_TIMESTAMP_UNAVAILABLE", "details": "No DATE_ONLY event creates an unjustified same-day reaction."},
        {"component": "consensus_surprise_research", "status": "NOT_PERFORMED_CONSENSUS_UNAVAILABLE", "details": "Consensus and surprise remain null."},
    ])
    return coverage, reactions, status


def _file_hash(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _relative(path: Path) -> str:
    return str(path.resolve().relative_to(ROOT)) if path.resolve().is_relative_to(ROOT) else str(path)


def _git(*args: str) -> str:
    try:
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def _finding_status(relationships: pd.DataFrame, feature_ids: Iterable[str]) -> str:
    selected = relationships.loc[relationships["feature_id"].isin(list(feature_ids))]
    reliable = selected.loc[selected["reliable_sample"].astype(bool)]
    significant = reliable.loc[reliable["global_fdr_significant"].astype(bool)]
    if reliable.empty:
        return "NO_RELIABLE_PRIMARY_TESTS"
    if significant.empty:
        return "NO_GLOBAL_FDR_SIGNIFICANT_HISTORICAL_ASSOCIATIONS"
    return "GLOBAL_FDR_SUPPORTED_HISTORICAL_ASSOCIATIONS_PRESENT"


def _render_report(handoff: Mapping[str, Any]) -> str:
    significant = handoff["global_fdr_significant_relationships"]
    finding = (
        f"{len(significant)} globally FDR-supported historical associations were found."
        if significant else "No primary relationship passed the global BH-FDR threshold."
    )
    return "\n".join([
        "# NQ Part 3 — Market-Driver × NQ Relationship Research", "",
        "## Scope", "",
        "This report studies historical associations between preregistered PIT-governed market drivers and subsequent NQ returns. It is not causal identification, a trading strategy, a score, a scenario, or an exact futures P&L study.", "",
        "## Frozen confirmatory family", "",
        f"The family was frozen at 24 planned features × 5D/10D horizons. {handoff['primary_feature_count_available']} features were available; ambiguous CFTC definitions were marked `PRIMARY_UNAVAILABLE` rather than substituted. One global BH-FDR correction governs primary significance.", "",
        "## Timing and normalization", "",
        "Completed date-T information enters only at the first NQ close strictly after T. Continuous features use expanding strictly-prior median/MAD normalization, IQR fallback, a relative scale floor, and ±10 clipping. No 2026 price or outcome enters inference.", "",
        "## Statistical method", "",
        "Each primary relationship uses univariate OLS with Newey-West/HAC covariance and `maxlags = horizon_days`. Numerical p-values are floored at machine tiny. Within-family q-values are diagnostics only; global q-values determine confirmatory support.", "",
        "## Primary findings", "",
        finding, "Nominal p-values alone are not treated as support.", "",
        "## Cross-asset research", "",
        "GC, SI, HG, CL, NG, ES, RTY, ZN, ZT, and DXY are first-class explanatory inputs. Rolling co-movement, exploratory lead/lag, divergence, roll sensitivity, regime conditioning, and fixed-control shared-factor sensitivity are reported separately. No association is described as causal impact.", "",
        "## Liquidity, breadth, and source limits", "",
        "RRPONTSYD is the only formal primary liquidity input. WALCL, WTREGEN, WRBWFRBL, NFCI, STLFSI4, and conventional net liquidity remain deferred for unresolved publication timing. Historical NDX breadth remains `DEFERRED_SURVIVORSHIP_RISK`. Yahoo continuous futures remain auxiliary and cannot support exact roll, settlement, realtime, or P&L claims.", "",
        "## Event research", "",
        f"Event research status: `{handoff['event_research_status']}`. Official value series were not converted into event histories without defensible release availability. Existing Part 2 earnings infrastructure remains unchanged; consensus and surprise are never fabricated.", "",
        "## Handoff", "",
        f"Ready for Part 4: `{str(handoff['ready_for_part4']).lower()}`. Ready for Part 5 integration: `{str(handoff['ready_for_part5_integration']).lower()}`. Statistical significance is not required for research completion.", "",
    ])


def run_part3_pass2(
    *,
    config_path: Path = DEFAULT_CONFIG,
    timestamp: str | None = None,
) -> dict[str, Any]:
    config = load_config(config_path)
    now = timestamp or utc_now()
    research_start = date.fromisoformat(str(config["research_sample"]["start"]))
    research_end = date.fromisoformat(str(config["research_sample"]["end"]))
    output_dir = ROOT / config["outputs"]["directory"]
    cache_dir = ROOT / config["outputs"]["cache_directory"]
    report_path = ROOT / config["outputs"]["report"]
    output_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)

    features, coverage = build_primary_features(
        config, research_start=research_start, research_end=research_end,
    )
    prices = pd.read_csv(ROOT / config["price"]["path"], encoding="utf-8-sig")
    return_suspects = _suspect_dates(ROOT / config["roll_sensitivity"]["return_suspects"], "NQ=F")
    volume_suspects = _suspect_dates(ROOT / config["roll_sensitivity"]["volume_suspects"], "NQ=F")
    panel = attach_nq_outcomes(
        features, prices, research_end=research_end,
        return_suspects=return_suspects, volume_suspects=volume_suspects,
    )
    atomic_csv(features, cache_dir / "primary_feature_observations.csv")
    atomic_csv(panel, cache_dir / "primary_relationship_panel.csv")

    relationships, fdr = primary_relationships(panel, coverage, config)
    diagnostics = feature_value_diagnostics(features, coverage)
    quintiles = quintile_summary(panel, int(config["quintiles"]["minimum_per_quintile"]))
    stability = rolling_stability(panel, config)
    roll = roll_sensitivity(panel, relationships, float(config["roll_sensitivity"]["material_coefficient_change"]))
    regimes = regime_conditioned_summary(panel, config)
    cross_relationships = relationships.loc[relationships["feature_id"].isin(CROSS_FEATURE_IDS)].copy()
    cross_relationships["interpretation"] = "HISTORICAL_ASSOCIATION_NOT_CAUSAL"
    cross_relationships["source_role"] = "AUXILIARY"
    cross_relationships["valid_for_exact_futures_pnl"] = False
    rolling_corr, rolling_corr_cache = cross_asset_rolling_correlations(config, research_end)
    atomic_csv(rolling_corr_cache, cache_dir / "cross_asset_rolling_correlations.csv")
    lead_lag = cross_asset_lead_lag(config, research_end)
    divergence = cross_asset_divergence(config, research_end)
    shared_factor = shared_factor_sensitivity(panel, relationships)
    event_coverage, event_reactions, event_status = event_research_outputs(config)

    pass1_catalog = pd.read_csv(ROOT / "analysis/nq/results/part3/pass1/part3_feature_catalog.csv", encoding="utf-8-sig")
    secondary_count = int(pass1_catalog["historical_research_allowed"].astype(bool).sum() - len(PRIMARY_FEATURE_IDS))
    frames = {
        "primary_relationship_summary.csv": relationships,
        "primary_fdr_summary.csv": fdr,
        "feature_coverage_summary.csv": coverage,
        "feature_value_diagnostics.csv": diagnostics,
        "quintile_summary.csv": quintiles,
        "rolling_stability_summary.csv": stability,
        "roll_sensitivity_summary.csv": roll,
        "regime_conditioned_summary.csv": regimes,
        "cross_asset_relationship_summary.csv": cross_relationships,
        "cross_asset_rolling_correlation_summary.csv": rolling_corr,
        "cross_asset_lead_lag_summary.csv": lead_lag,
        "cross_asset_divergence_summary.csv": divergence,
        "cross_asset_shared_factor_sensitivity.csv": shared_factor,
        "event_coverage_summary.csv": event_coverage,
        "event_reaction_summary.csv": event_reactions,
        "event_research_status.csv": event_status,
    }
    for name, frame in frames.items():
        atomic_csv(frame, output_dir / name)

    available_features = coverage.loc[coverage["availability_status"].eq("AVAILABLE"), "feature_id"].tolist()
    reliable = relationships.loc[relationships["reliable_sample"].astype(bool)]
    significant = reliable.loc[reliable["global_fdr_significant"].astype(bool)]
    family_counts = {
        family: int(group["within_family_q_value"].le(0.05).sum())
        for family, group in reliable.groupby("family")
    }
    cross_significant = significant.loc[significant["feature_id"].isin(CROSS_FEATURE_IDS)]
    handoff = {
        "part": 3, "pass": 2, "status": "COMPLETE", "as_of": now,
        "research_start": research_start.isoformat(), "research_end": research_end.isoformat(),
        "oos_start": str(config["research_sample"]["oos_start"]),
        "price_source": config["price"]["source"], "price_source_role": config["price"]["source_role"],
        "valid_for_exact_futures_pnl": False,
        "primary_feature_count_planned": len(PRIMARY_FEATURE_IDS),
        "primary_feature_count_available": len(available_features),
        "primary_horizons": list(PRIMARY_HORIZONS),
        "primary_test_count": len(available_features) * len(PRIMARY_HORIZONS),
        "reliable_primary_test_count": len(reliable),
        "global_fdr_significant_count": len(significant),
        "global_fdr_significant_relationships": significant[["feature_id", "horizon_days", "coefficient", "coefficient_bps", "global_q_value"]].to_dict("records"),
        "family_diagnostic_significant_counts": family_counts,
        "secondary_feature_count": secondary_count,
        "roll_sensitivity_warnings": roll.loc[roll["material_change"].astype(bool), ["feature_id", "horizon_days", "sample"]].to_dict("records"),
        "stability_warnings": stability.loc[stability["stability_status"].eq("STABILITY_WARNING"), ["feature_id", "horizon_days", "valid_window_count"]].to_dict("records"),
        "regime_low_sample_warnings": regimes.loc[regimes["sample_status"].eq("LOW_SAMPLE"), ["feature_id", "horizon_days", "regime", "n"]].to_dict("records"),
        "cross_asset_primary_features": list(CROSS_FEATURE_IDS),
        "cross_asset_research_status": _finding_status(relationships, CROSS_FEATURE_IDS),
        "cross_asset_primary_significant_relationships": cross_significant[["feature_id", "horizon_days", "coefficient", "global_q_value"]].to_dict("records"),
        "cross_asset_lead_lag_status": "EXPLORATORY_SEPARATE_BH_FDR_COMPLETE",
        "shared_factor_sensitivity_status": "SHARED_FACTOR_SENSITIVITY_ONLY_COMPLETE",
        "liquidity_deferred_pit_features": list(config["pit_unclear_exclusions"]),
        "historical_breadth_status": "DEFERRED_SURVIVORSHIP_RISK",
        "market_driver_research_status": "COMPLETE",
        "event_schema_ready": True,
        "event_research_status": "DEFERRED_RELEASE_TIMESTAMP_UNAVAILABLE",
        "event_types_with_valid_history": [],
        "event_types_deferred": event_coverage["event_type"].tolist(),
        "events_with_actuals": 0, "events_with_consensus": 0,
        "bls_status": "PARSER_READY_NOT_TESTED_THIS_RUN",
        "census_status": "PARSER_READY_NOT_TESTED_THIS_RUN",
        "yahoo_current_mode": "EOD_AUXILIARY_OR_CURRENT_INTRADAY_AUXILIARY_BY_TIMESTAMP_NOT_REFRESHED_THIS_RUN",
        "finnhub_entitlement_status": "UNKNOWN", "cqg_status": "INTERFACE_ONLY",
        "rates_findings_status": _finding_status(relationships, PRIMARY_FEATURE_IDS[:5]),
        "liquidity_findings_status": _finding_status(relationships, ["rrpontsyd_change_5d"]),
        "credit_volatility_findings_status": _finding_status(relationships, PRIMARY_FEATURE_IDS[6:11]),
        "positioning_findings_status": "PRIMARY_UNAVAILABLE_AMBIGUOUS_CFTC_DEFINITION_SECONDARY_CONTEXT_ONLY",
        "2026_outcomes_included": False,
        "predictive_relationship_research_performed": True,
        "trading_strategy_generated": False, "directional_recommendation_generated": False,
        "scenario_generated": False, "composite_market_driver_score_generated": False,
        "ready_for_part4": bool(len(reliable) > 0),
        "ready_for_part5_integration": bool(len(reliable) > 0),
        "local_rerun_required": False,
    }
    handoff_path = output_dir / "part3_pass2_handoff.json"
    atomic_json(handoff, handoff_path)
    report_path.write_text(_render_report(handoff), encoding="utf-8")
    output_paths = [output_dir / name for name in frames] + [handoff_path, report_path]
    input_paths = [
        ROOT / config["price"]["path"], ROOT / config["regime"]["path"],
        ROOT / "analysis/nq/results/part3/pass1/part3_feature_catalog.csv",
        ROOT / "analysis/nq/results/part3/pass1/part3_pass1_handoff.json",
    ]
    manifest = {
        "part": 3, "pass": 2, "branch": _git("branch", "--show-current"),
        "git_commit_at_run": _git("rev-parse", "HEAD"), "run_timestamp": now,
        "required_head": REQUIRED_HEAD, "config_hash": _file_hash(config_path),
        "input_hashes": {_relative(path): _file_hash(path) for path in input_paths},
        "output_hashes": {_relative(path): _file_hash(path) for path in output_paths},
        "python_version": platform.python_version(),
        "package_versions": {name: importlib.metadata.version(name) for name in ("pandas", "numpy", "statsmodels", "PyYAML")},
        "primary_feature_ids": list(PRIMARY_FEATURE_IDS), "primary_horizons": list(PRIMARY_HORIZONS),
        "global_fdr_family": "ALL_AVAILABLE_PREREGISTERED_PRIMARY_FEATURES_X_5D_10D",
        "hac_maxlags_rule": "HORIZON_DAYS", "random_seeds": {},
        "tracked_output_max_bytes": max(path.stat().st_size for path in output_paths),
        "2026_outcomes_included": False,
    }
    manifest_path = output_dir / "part3_pass2_manifest.json"
    atomic_json(manifest, manifest_path)
    return {
        "handoff": handoff, "manifest": manifest, "frames": frames,
        "report_path": report_path, "manifest_path": manifest_path,
    }
