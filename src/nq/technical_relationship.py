"""NQ Part 4 Pass 2 technical relationship research and options readiness audit."""

from __future__ import annotations

from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd
import statsmodels.api as sm
import yaml

from src.market.technical import calculate_technical_features
from src.nq.macro_relationship import benjamini_hochberg
from src.nq.market_driver_relationship import P_VALUE_FLOOR, _hac_fit, _suspect_dates, robust_prior_only_normalize
from src.nq.providers.base import atomic_csv, atomic_json
from src.nq.technical import load_nq_bars


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config/nq_part4_pass2_v1.yaml"
REQUIRED_HEAD = "8910aa1c9efaa5a8ed94038ad4ad926e49e87971"
PRIMARY_FEATURE_IDS = (
    "distance_to_MA20", "distance_to_MA50", "distance_to_MA200", "MA20_minus_MA50",
    "MA50_minus_MA200", "RSI14", "RSI14_change", "MACD_histogram", "BB_percent_b",
    "BB_width", "ATR_pct", "realized_vol_20d", "distance_to_20d_high",
    "distance_to_52w_high", "relative_volume",
)
PRIMARY_HORIZONS = (5, 10, 20)
ALL_HORIZONS = (1, 3, 5, 10, 20)
PATTERN_COLUMNS = (
    "doji", "hammer", "inverted_hammer", "shooting_star", "bullish_engulfing", "bearish_engulfing",
)
FROZEN_PATHS = (
    "analysis/nq/results/part1", "analysis/nq/results/part2", "analysis/nq/results/part3",
    "analysis/nq/results/part4/pass1", "analysis/nq/research/PART4_PASS1_TECHNICAL_OPTIONS_AUDIT.md",
    "config/nq_part4_v1.yaml", "config/technical_engine_v1.yaml", "config/options_engine_v1.yaml",
    "src/market/technical.py", "src/market/options.py", "src/nq/technical.py", "src/nq/options.py", "src/nq/part4.py",
)


class Part4Pass2Error(RuntimeError):
    """Raised when a Pass 2 governance invariant would be violated."""


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if config.get("schema_version") != 1 or config.get("part") != 4 or config.get("pass") != 2:
        raise Part4Pass2Error("config must declare schema_version=1, part=4, pass=2")
    if config.get("required_head") != REQUIRED_HEAD:
        raise Part4Pass2Error("required Part 4 Pass 1 head changed")
    if tuple(item["feature_id"] for item in config["primary_features"]) != PRIMARY_FEATURE_IDS:
        raise Part4Pass2Error("primary technical family or ordering changed")
    if tuple(config["price"]["primary_horizons"]) != PRIMARY_HORIZONS:
        raise Part4Pass2Error("primary horizons must remain 5D/10D/20D")
    if str(config["research_sample"]["end"]) != "2025-12-31":
        raise Part4Pass2Error("research end must remain 2025-12-31")
    if any(bool(value) for value in config["scope"].values()):
        raise Part4Pass2Error("Part 4 Pass 2 prohibited scope is enabled")
    return config


def assert_frozen_upstream(config: Mapping[str, Any]) -> None:
    current = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()
    if current != config["required_head"]:
        raise Part4Pass2Error(f"required head {config['required_head']}; found {current}")
    result = subprocess.run(["git", "diff", "--quiet", config["required_head"], "--", *FROZEN_PATHS], cwd=ROOT)
    if result.returncode:
        raise Part4Pass2Error("frozen Part 1-4 Pass 1 files changed")


def _families(config: Mapping[str, Any]) -> dict[str, str]:
    return {item["feature_id"]: item["family"] for item in config["primary_features"]}


def _research_bars(config: Mapping[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    pass1 = yaml.safe_load((ROOT / config["frozen_pass1_config"]).read_text(encoding="utf-8"))
    full = load_nq_bars(pass1)
    audit = dict(full.attrs)
    end = pd.Timestamp(config["research_sample"]["end"], tz="UTC")
    research = full.loc[full["timestamp"].le(end)].copy().reset_index(drop=True)
    if research["timestamp"].dt.year.eq(2026).any():
        raise Part4Pass2Error("2026 bars entered research calculations")
    return full, research, audit


def build_feature_panel(config: Mapping[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any], pd.DataFrame, dict[str, Any]]:
    full, bars, quality_audit = _research_bars(config)
    common = calculate_technical_features(bars, interval="1D")
    indicators = common["indicators"].copy()
    indicators["MA20_minus_MA50"] = indicators["MA20"] / indicators["MA50"] - 1
    indicators["MA50_minus_MA200"] = indicators["MA50"] / indicators["MA200"] - 1
    families = _families(config)
    feature_frames: list[pd.DataFrame] = []
    coverage = []
    start = pd.Timestamp(config["research_sample"]["start"], tz="UTC")
    end = pd.Timestamp(config["research_sample"]["end"], tz="UTC")
    for feature_id in PRIMARY_FEATURE_IDS:
        raw = pd.DataFrame({
            "signal_date": indicators["timestamp"],
            "information_date": indicators["timestamp"],
            "raw_feature_value": pd.to_numeric(indicators[feature_id], errors="coerce"),
        }).dropna(subset=["raw_feature_value"])
        normalized = robust_prior_only_normalize(
            raw,
            minimum_prior_history=int(config["normalization"]["minimum_prior_history"]),
            relative_scale_floor=float(config["normalization"]["relative_scale_floor"]),
            clip_limit=float(config["normalization"]["clip_limit"]),
        )
        selected = normalized.loc[normalized["information_date"].between(start, end)].copy()
        selected["feature_id"] = feature_id
        selected["family"] = families[feature_id]
        selected["asset"] = "NQ"
        selected["symbol"] = "NQ=F"
        selected["provider"] = "Yahoo Finance"
        selected["source_role"] = config["price"]["source_role"]
        selected["continuous_or_actual_contract"] = "HISTORICAL_CONTINUOUS_AUXILIARY"
        selected["adjustment_method"] = "PROVIDER_CONTINUOUS_SERIES"
        selected["input_quality_status"] = "INVALID_OHLC_EXCLUDED_WITH_AUDIT"
        feature_frames.append(selected)
        coverage.append({
            "feature_id": feature_id, "family": families[feature_id], "availability_status": "AVAILABLE",
            "raw_observation_count": len(raw), "research_observation_count": len(selected),
            "normalized_research_observation_count": int(selected["research_feature_value"].notna().sum()),
            "first_signal_date": selected["signal_date"].min(), "last_signal_date": selected["signal_date"].max(),
            "information_timing": "COMPLETED_DAILY_BAR_T_ENTRY_STRICTLY_AFTER_T",
            "normalization": "EXPANDING_PRIOR_ONLY_ROBUST_Z", "primary_confirmatory": True,
        })
    return pd.concat(feature_frames, ignore_index=True), pd.DataFrame(coverage), common, full, quality_audit


def _roll_dates(config: Mapping[str, Any]) -> tuple[set[pd.Timestamp], set[pd.Timestamp]]:
    symbol = "NQ=F"
    return (
        _suspect_dates(ROOT / config["roll_sensitivity"]["return_suspects"], symbol),
        _suspect_dates(ROOT / config["roll_sensitivity"]["volume_suspects"], symbol),
    )


def attach_outcomes(signals: pd.DataFrame, bars: pd.DataFrame, config: Mapping[str, Any]) -> pd.DataFrame:
    """Attach T+1-entry outcomes, MAE/MFE, and roll flags without 2026 exits."""

    price = bars.copy().sort_values("timestamp").reset_index(drop=True)
    end = pd.Timestamp(config["research_sample"]["end"], tz="UTC")
    price = price.loc[price["timestamp"].le(end)].reset_index(drop=True)
    dates = pd.DatetimeIndex(price["timestamp"])
    closes = price["Close"].to_numpy(float)
    return_suspects, volume_suspects = _roll_dates(config)
    records: list[dict[str, Any]] = []
    for signal in signals.to_dict("records"):
        signal_date = pd.Timestamp(signal["signal_date"])
        if signal_date.tzinfo is None:
            signal_date = signal_date.tz_localize("UTC")
        entry_position = int(dates.searchsorted(signal_date, side="right"))
        for horizon in ALL_HORIZONS:
            exit_position = entry_position + horizon
            valid = entry_position < len(price) and exit_position < len(price) and dates[exit_position] <= end
            entry_date = dates[entry_position] if entry_position < len(price) else pd.NaT
            exit_date = dates[exit_position] if valid else pd.NaT
            entry_close = closes[entry_position] if entry_position < len(price) else np.nan
            exit_close = closes[exit_position] if valid else np.nan
            path_returns = closes[entry_position + 1:exit_position + 1] / entry_close - 1 if valid and entry_close > 0 else np.array([])
            outcome_dates = set(dates[entry_position:exit_position + 1].tz_localize(None).normalize()) if valid else set()
            records.append({
                **signal, "information_available_date": entry_date, "horizon_days": horizon,
                "horizon_role": config["price"]["horizon_roles"].get(horizon, "SECONDARY_DIAGNOSTIC"),
                "entry_position": entry_position, "entry_date": entry_date, "exit_date": exit_date,
                "entry_close": entry_close, "exit_close": exit_close,
                "forward_return": exit_close / entry_close - 1 if valid and entry_close > 0 else np.nan,
                "maximum_adverse_excursion": float(min(0.0, path_returns.min())) if path_returns.size else np.nan,
                "maximum_favorable_excursion": float(max(0.0, path_returns.max())) if path_returns.size else np.nan,
                "return_roll_suspect": bool(outcome_dates & return_suspects),
                "volume_roll_suspect": bool(outcome_dates & volume_suspects), "outcome_valid": bool(valid),
            })
    result = pd.DataFrame(records)
    if pd.to_datetime(result["exit_date"], errors="coerce", utc=True).dt.year.eq(2026).any():
        raise Part4Pass2Error("2026 exit entered inference")
    valid = result["entry_date"].notna()
    if not (pd.to_datetime(result.loc[valid, "entry_date"], utc=True) > pd.to_datetime(result.loc[valid, "signal_date"], utc=True)).all():
        raise Part4Pass2Error("same-bar technical entry detected")
    return result


def primary_relationships(panel: pd.DataFrame, config: Mapping[str, Any]) -> pd.DataFrame:
    rows = []
    minimum_n = int(config["inference"]["minimum_n"])
    minimum_years = int(config["inference"]["minimum_unique_signal_years"])
    for feature_id in PRIMARY_FEATURE_IDS:
        family = _families(config)[feature_id]
        for horizon in PRIMARY_HORIZONS:
            sample = panel.loc[panel["feature_id"].eq(feature_id) & panel["horizon_days"].eq(horizon)].dropna(subset=["research_feature_value", "forward_return"])
            years = int(pd.to_datetime(sample["signal_date"], utc=True).dt.year.nunique())
            fit = _hac_fit(sample, horizon)
            reliable = len(sample) >= minimum_n and years >= minimum_years and fit["model_status"] == "OK"
            rows.append({
                "feature_id": feature_id, "family": family, "horizon_days": horizon,
                "horizon_role": config["price"]["horizon_roles"][horizon], "n": len(sample), "unique_signal_years": years,
                "pearson_correlation": sample["research_feature_value"].corr(sample["forward_return"]) if len(sample) > 1 else np.nan,
                "spearman_correlation": sample["research_feature_value"].corr(sample["forward_return"], method="spearman") if len(sample) > 1 else np.nan,
                **fit, "reliable_sample": reliable, "reliability_status": "RELIABLE" if reliable else "LOW_SAMPLE_OR_UNRELIABLE",
                "evidence_role": "PRIMARY_CONFIRMATORY", "global_q_value": np.nan,
                "within_family_q_value": np.nan, "global_fdr_significant": False,
            })
    result = pd.DataFrame(rows)
    reliable = result["reliable_sample"] & result["p_value"].notna()
    result.loc[reliable, "global_q_value"] = np.maximum(benjamini_hochberg(result.loc[reliable, "p_value"]), P_VALUE_FLOOR)
    for _, indexes in result.loc[reliable].groupby("family").groups.items():
        result.loc[indexes, "within_family_q_value"] = np.maximum(benjamini_hochberg(result.loc[indexes, "p_value"]), P_VALUE_FLOOR)
    result["global_fdr_significant"] = result["reliable_sample"] & result["global_q_value"].le(float(config["inference"]["global_fdr_alpha"]))
    return result


def feature_value_diagnostics(features: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for feature_id, sample in features.groupby("feature_id", sort=False):
        z = sample["research_feature_value"].dropna()
        rows.append({
            "feature_id": feature_id, "n_raw": len(sample), "n_normalized": len(z),
            "raw_min": sample["raw_feature_value"].min(), "raw_median": sample["raw_feature_value"].median(), "raw_max": sample["raw_feature_value"].max(),
            "research_min": z.min(), "research_median": z.median(), "research_max": z.max(),
            "clipped_count": int(sample["normalization_clipped"].sum()),
            "insufficient_variation_count": int(sample["quality_flag"].eq("INSUFFICIENT_ROBUST_VARIATION").sum()),
            "normalization_future_safe": True,
        })
    return pd.DataFrame(rows)


def secondary_horizon_summary(panel: pd.DataFrame) -> pd.DataFrame:
    """Descriptive 1D/3D relationships kept outside the primary FDR family."""

    rows = []
    for feature_id in PRIMARY_FEATURE_IDS:
        for horizon in (1, 3):
            sample = panel.loc[panel["feature_id"].eq(feature_id) & panel["horizon_days"].eq(horizon)].dropna(subset=["research_feature_value", "forward_return"])
            fit = _hac_fit(sample, horizon)
            coefficient = fit["coefficient"]
            rows.append({
                "feature_id": feature_id, "horizon_days": horizon, "n": len(sample),
                "pearson_correlation": sample["research_feature_value"].corr(sample["forward_return"]) if len(sample) > 1 else np.nan,
                "spearman_correlation": sample["research_feature_value"].corr(sample["forward_return"], method="spearman") if len(sample) > 1 else np.nan,
                "coefficient": coefficient,
                "effect_direction": "POSITIVE" if np.isfinite(coefficient) and coefficient > 0 else "NEGATIVE" if np.isfinite(coefficient) and coefficient < 0 else "UNAVAILABLE",
                "evidence_role": "SECONDARY_DIAGNOSTIC", "primary_significance_eligible": False,
                "exploratory_p_value_reported": False,
            })
    return pd.DataFrame(rows)


def quintile_summary(panel: pd.DataFrame, config: Mapping[str, Any]) -> pd.DataFrame:
    rows = []
    minimum = int(config["quintiles"]["minimum_per_quintile"])
    selected = panel.loc[panel["horizon_days"].isin(PRIMARY_HORIZONS)].dropna(subset=["prior_quintile", "forward_return"])
    for (feature_id, horizon), sample in selected.groupby(["feature_id", "horizon_days"], sort=False):
        q1 = sample.loc[sample["prior_quintile"].eq(1), "forward_return"]
        q5 = sample.loc[sample["prior_quintile"].eq(5), "forward_return"]
        valid = len(q1) >= minimum and len(q5) >= minimum
        rows.append({
            "feature_id": feature_id, "horizon_days": horizon,
            "q1_n": len(q1), "q1_mean": q1.mean() if valid else np.nan, "q1_median": q1.median() if valid else np.nan, "q1_positive_rate": q1.gt(0).mean() if valid else np.nan,
            "q5_n": len(q5), "q5_mean": q5.mean() if valid else np.nan, "q5_median": q5.median() if valid else np.nan, "q5_positive_rate": q5.gt(0).mean() if valid else np.nan,
            "q5_minus_q1": q5.mean() - q1.mean() if valid else np.nan,
            "status": "DIAGNOSTIC_OK" if valid else "LOW_QUINTILE_SAMPLE", "evidence_role": "DIAGNOSTIC_ONLY",
        })
    return pd.DataFrame(rows)


def rolling_stability(panel: pd.DataFrame, config: Mapping[str, Any]) -> pd.DataFrame:
    rows = []
    settings = config["stability"]
    for feature_id in PRIMARY_FEATURE_IDS:
        for horizon in PRIMARY_HORIZONS:
            sample = panel.loc[panel["feature_id"].eq(feature_id) & panel["horizon_days"].eq(horizon)].dropna(subset=["research_feature_value", "forward_return"]).sort_values("signal_date").reset_index(drop=True)
            coefficients = []
            window = int(settings["window_sessions"])
            for start in range(0, max(0, len(sample) - window + 1), int(settings["step_sessions"])):
                subset = sample.iloc[start:start + window]
                if len(subset) >= int(settings["minimum_window_n"]):
                    fit = _hac_fit(subset, horizon)
                    if fit["model_status"] == "OK":
                        coefficients.append(fit["coefficient"])
            positive = sum(value > 0 for value in coefficients)
            negative = sum(value < 0 for value in coefficients)
            agreement = max(positive, negative) / len(coefficients) if coefficients else np.nan
            stable = len(coefficients) >= int(settings["minimum_valid_windows"]) and agreement >= float(settings["directional_agreement_threshold"])
            rows.append({
                "feature_id": feature_id, "horizon_days": horizon, "window_sessions": window,
                "step_sessions": int(settings["step_sessions"]), "valid_window_count": len(coefficients),
                "positive_window_count": positive, "negative_window_count": negative,
                "median_coefficient": np.median(coefficients) if coefficients else np.nan,
                "min_coefficient": np.min(coefficients) if coefficients else np.nan,
                "max_coefficient": np.max(coefficients) if coefficients else np.nan,
                "sign_agreement_rate": agreement, "stable_direction": stable,
                "stability_status": "STABLE" if stable else "STABILITY_WARNING",
            })
    return pd.DataFrame(rows)


def roll_sensitivity(panel: pd.DataFrame, relationships: pd.DataFrame, config: Mapping[str, Any]) -> pd.DataFrame:
    base = relationships.set_index(["feature_id", "horizon_days"])["coefficient"].to_dict()
    rows = []
    threshold = float(config["roll_sensitivity"]["material_coefficient_change"])
    for feature_id in PRIMARY_FEATURE_IDS:
        for horizon in PRIMARY_HORIZONS:
            group = panel.loc[panel["feature_id"].eq(feature_id) & panel["horizon_days"].eq(horizon)]
            masks = {
                "ALL": pd.Series(True, index=group.index),
                "EXCLUDE_RETURN_SUSPECTS": ~group["return_roll_suspect"].astype(bool),
                "EXCLUDE_RETURN_OR_VOLUME_SUSPECTS": ~(group["return_roll_suspect"].astype(bool) | group["volume_roll_suspect"].astype(bool)),
            }
            for name, mask in masks.items():
                sample = group.loc[mask]
                fit = _hac_fit(sample, horizon)
                coefficient = fit["coefficient"]
                original = base[(feature_id, horizon)]
                change = coefficient - original if np.isfinite(coefficient) and np.isfinite(original) else np.nan
                sign_change = bool(np.isfinite(coefficient) and np.isfinite(original) and np.sign(coefficient) != np.sign(original))
                rows.append({
                    "feature_id": feature_id, "horizon_days": horizon, "sample": name,
                    "n": len(sample.dropna(subset=["research_feature_value", "forward_return"])),
                    "coefficient": coefficient, "all_coefficient": original, "coefficient_change": change,
                    "sign_change": sign_change, "material_change": bool(name != "ALL" and (sign_change or (np.isfinite(change) and abs(change) >= threshold))),
                    "continuous_auxiliary_roll_clean_claim": False,
                })
    return pd.DataFrame(rows)


def nonoverlap_sensitivity(panel: pd.DataFrame, relationships: pd.DataFrame) -> pd.DataFrame:
    base = relationships.set_index(["feature_id", "horizon_days"])["coefficient"].to_dict()
    rows = []
    for feature_id in PRIMARY_FEATURE_IDS:
        for horizon in PRIMARY_HORIZONS:
            sample = panel.loc[panel["feature_id"].eq(feature_id) & panel["horizon_days"].eq(horizon)].dropna(subset=["research_feature_value", "forward_return"]).sort_values("entry_position")
            keep = []
            last_position = None
            for index, position in zip(sample.index, sample["entry_position"]):
                if last_position is None or int(position) - last_position >= horizon:
                    keep.append(index)
                    last_position = int(position)
            thinned = sample.loc[keep]
            fit = _hac_fit(thinned, 0)
            original = base[(feature_id, horizon)]
            coefficient = fit["coefficient"]
            rows.append({
                "feature_id": feature_id, "horizon_days": horizon, "n": len(thinned),
                "fixed_start_offset": 0, "minimum_entry_spacing_sessions": horizon, "offset_search_performed": False,
                "coefficient": coefficient, "main_hac_coefficient": original,
                "sign_preserved": bool(np.isfinite(coefficient) and np.isfinite(original) and np.sign(coefficient) == np.sign(original)),
                "magnitude_ratio": coefficient / original if np.isfinite(coefficient) and np.isfinite(original) and original != 0 else np.nan,
                "status": fit["model_status"], "evidence_role": "NONOVERLAPPING_SENSITIVITY_ONLY",
            })
    return pd.DataFrame(rows)


def weekly_thinned_sensitivity(panel: pd.DataFrame, relationships: pd.DataFrame) -> pd.DataFrame:
    base = relationships.set_index(["feature_id", "horizon_days"])["coefficient"].to_dict()
    rows = []
    for feature_id in PRIMARY_FEATURE_IDS:
        for horizon in PRIMARY_HORIZONS:
            sample = panel.loc[panel["feature_id"].eq(feature_id) & panel["horizon_days"].eq(horizon)].dropna(subset=["research_feature_value", "forward_return"]).sort_values("signal_date").copy()
            sample["completed_week"] = pd.to_datetime(sample["signal_date"], utc=True).dt.tz_localize(None).dt.to_period("W-FRI")
            thinned = sample.groupby("completed_week", sort=True).tail(1)
            fit = _hac_fit(thinned, horizon)
            original = base[(feature_id, horizon)]
            coefficient = fit["coefficient"]
            rows.append({
                "feature_id": feature_id, "horizon_days": horizon, "n": len(thinned),
                "weekly_rule": "LAST_COMPLETED_TRADING_SESSION_OF_W_FRI_WEEK", "weekday_search_performed": False,
                "coefficient": coefficient, "main_hac_coefficient": original,
                "sign_preserved": bool(np.isfinite(coefficient) and np.isfinite(original) and np.sign(coefficient) == np.sign(original)),
                "status": fit["model_status"], "evidence_role": "WEEKLY_THINNED_SENSITIVITY_ONLY",
            })
    return pd.DataFrame(rows)


def regime_conditioned(panel: pd.DataFrame, config: Mapping[str, Any]) -> pd.DataFrame:
    regimes = pd.read_csv(ROOT / config["regime"]["path"], encoding="utf-8-sig")
    regimes["month"] = pd.to_datetime(regimes["date"]).dt.to_period("M")
    mapping = regimes.set_index("month")["regime"].to_dict()
    selected = panel.loc[panel["horizon_days"].isin(PRIMARY_HORIZONS)].copy()
    selected["month"] = pd.to_datetime(selected["signal_date"], utc=True).dt.tz_localize(None).dt.to_period("M")
    selected["regime"] = selected["month"].map(mapping)
    rows = []
    for (feature_id, horizon, regime), sample in selected.dropna(subset=["regime"]).groupby(["feature_id", "horizon_days", "regime"], sort=True):
        valid = sample.dropna(subset=["research_feature_value", "forward_return"])
        months = int(valid["month"].nunique())
        reliable = len(valid) >= int(config["regime"]["minimum_n"]) and months >= int(config["regime"]["minimum_unique_months"])
        fit = _hac_fit(valid, int(horizon)) if reliable else {"coefficient": np.nan}
        rows.append({
            "feature_id": feature_id, "horizon_days": horizon, "regime": regime, "n": len(valid),
            "unique_regime_months": months, "coefficient": fit["coefficient"],
            "pearson_correlation": valid["research_feature_value"].corr(valid["forward_return"]) if len(valid) > 1 else np.nan,
            "sample_status": "DESCRIPTIVE_OK" if reliable else "LOW_REGIME_SAMPLE",
            "evidence_role": "SECONDARY_DIAGNOSTIC_NO_REGIME_WEIGHTS",
        })
    return pd.DataFrame(rows)


def _context_panel(common: Mapping[str, Any], bars: pd.DataFrame, config: Mapping[str, Any]) -> pd.DataFrame:
    indicators = common["indicators"].copy()
    start = pd.Timestamp(config["research_sample"]["start"], tz="UTC")
    end = pd.Timestamp(config["research_sample"]["end"], tz="UTC")
    context = indicators.loc[indicators["timestamp"].between(start, end), ["timestamp", "trend_state", "breakout_state", "Close"]].rename(columns={"timestamp": "signal_date"})
    context["trend_transition"] = np.where(context["trend_state"].ne(context["trend_state"].shift(1)), "ENTER_" + context["trend_state"].astype(str), "NO_STATE_CHANGE")
    previous_break = context["breakout_state"].shift(1)
    context["breakout_event"] = np.select(
        [previous_break.eq("NO_BREAK") & context["breakout_state"].eq("BREAKOUT_20D"), previous_break.eq("NO_BREAK") & context["breakout_state"].eq("BREAKDOWN_20D")],
        ["NO_BREAK_TO_BREAKOUT", "NO_BREAK_TO_BREAKDOWN"], default="NO_EVENT",
    )
    candles = common["candlesticks"][["timestamp", *PATTERN_COLUMNS]].rename(columns={"timestamp": "signal_date"})
    context = context.merge(candles, on="signal_date", how="left")
    return attach_outcomes(context, bars, config)


def state_transition_summary(context: pd.DataFrame) -> pd.DataFrame:
    rows = []
    selected = context.loc[context["horizon_days"].isin(PRIMARY_HORIZONS)]
    for horizon in PRIMARY_HORIZONS:
        horizon_sample = selected.loc[selected["horizon_days"].eq(horizon)]
        for state, sample in horizon_sample.groupby("trend_state", sort=True):
            returns = sample["forward_return"].dropna()
            rows.append({"sample_type": "ALL_ELIGIBLE_DAILY_OBSERVATIONS_PERSISTENCE_WARNING", "state_or_event": state, "horizon_days": horizon, "n": len(returns), "mean_return": returns.mean(), "median_return": returns.median(), "positive_rate": returns.gt(0).mean(), "evidence_role": "SECONDARY_STATE_CONDITIONED"})
        transitions = horizon_sample.loc[~horizon_sample["trend_transition"].eq("NO_STATE_CHANGE")]
        for event, sample in transitions.groupby("trend_transition", sort=True):
            returns = sample["forward_return"].dropna()
            rows.append({"sample_type": "STATE_TRANSITION_EVENTS_ONLY", "state_or_event": event, "horizon_days": horizon, "n": len(returns), "mean_return": returns.mean(), "median_return": returns.median(), "positive_rate": returns.gt(0).mean(), "evidence_role": "SECONDARY_STATE_CONDITIONED"})
    return pd.DataFrame(rows)


def breakout_summary(context: pd.DataFrame) -> pd.DataFrame:
    rows = []
    events = context.loc[~context["breakout_event"].eq("NO_EVENT")]
    for (event, horizon), sample in events.groupby(["breakout_event", "horizon_days"], sort=True):
        valid = sample.dropna(subset=["forward_return"])
        rows.append({
            "event": event, "horizon_days": horizon, "n": len(valid),
            "mean_forward_return": valid["forward_return"].mean(), "median_forward_return": valid["forward_return"].median(),
            "positive_rate": valid["forward_return"].gt(0).mean(), "mean_mae": valid["maximum_adverse_excursion"].mean(),
            "mean_mfe": valid["maximum_favorable_excursion"].mean(), "evidence_role": "EXPLORATORY_TRANSITION_EVENTS_NO_TRADING_RULE",
        })
    return pd.DataFrame(rows)


def _intercept_hac(values: pd.Series, horizon: int) -> tuple[float, float]:
    valid = pd.to_numeric(values, errors="coerce").dropna()
    if len(valid) < 3:
        return np.nan, np.nan
    model = sm.OLS(valid.to_numpy(float), np.ones((len(valid), 1))).fit(cov_type="HAC", cov_kwds={"maxlags": horizon})
    return float(model.params[0]), max(float(model.pvalues[0]), P_VALUE_FLOOR)


def candlestick_summary(context: pd.DataFrame, config: Mapping[str, Any]) -> pd.DataFrame:
    rows = []
    minimum = int(config["patterns"]["minimum_reliable_count"])
    for pattern in PATTERN_COLUMNS:
        for horizon in ALL_HORIZONS:
            sample = context.loc[context[pattern].astype(bool) & context["horizon_days"].eq(horizon)].dropna(subset=["forward_return"])
            mean, p_value = _intercept_hac(sample["forward_return"], horizon)
            reliable = len(sample) >= minimum
            rows.append({
                "pattern": pattern.upper(), "horizon_days": horizon, "n": len(sample),
                "mean_forward_return": mean, "median_forward_return": sample["forward_return"].median(),
                "positive_rate": sample["forward_return"].gt(0).mean(), "mean_mae": sample["maximum_adverse_excursion"].mean(),
                "mean_mfe": sample["maximum_favorable_excursion"].mean(), "p_value": p_value,
                "reliable_pattern_count": reliable, "exploratory_q_value": np.nan,
                "exploratory_fdr_significant": False, "evidence_role": "EXPLORATORY_PATTERN_FAMILY",
            })
    result = pd.DataFrame(rows)
    valid = result["reliable_pattern_count"] & result["p_value"].notna()
    result.loc[valid, "exploratory_q_value"] = np.maximum(benjamini_hochberg(result.loc[valid, "p_value"]), P_VALUE_FLOOR)
    result["exploratory_fdr_significant"] = result["reliable_pattern_count"] & result["exploratory_q_value"].le(0.05)
    return result


def chart_pattern_summary(common: Mapping[str, Any]) -> pd.DataFrame:
    detections = common["chart_patterns"]
    rows = []
    for pattern in ("HEAD_AND_SHOULDERS", "INVERSE_HEAD_AND_SHOULDERS"):
        selected = detections.loc[detections["pattern"].eq(pattern)] if not detections.empty else detections
        rows.append({
            "pattern": pattern, "detection_count": len(selected),
            "availability_basis": "RIGHT_SHOULDER_CONFIRMATION_DATE_OR_LATER",
            "research_status": "INSUFFICIENT_SAMPLE" if len(selected) < 30 else "DESCRIPTIVE_DETECTIONS_AVAILABLE_NO_INFERENCE_WITHOUT_STATE_EVENT_DATE",
            "backdated_to_head_or_shoulder": False, "geometry_threshold_relaxed": False,
            "notes": "Pass 1 final pattern state does not timestamp later confirmation/invalidation transitions; no return inference is forced.",
        })
    return pd.DataFrame(rows)


def structure_summary(common: Mapping[str, Any], bars: pd.DataFrame, config: Mapping[str, Any]) -> pd.DataFrame:
    indicators = common["indicators"]
    swings = common["swings"].sort_values("confirmation_date")
    start = pd.Timestamp(config["research_sample"]["start"], tz="UTC")
    end = pd.Timestamp(config["research_sample"]["end"], tz="UTC")
    signals = []
    for row in indicators.loc[indicators["timestamp"].between(start, end), ["timestamp", "Close"]].itertuples(index=False):
        known = swings.loc[pd.to_datetime(swings["confirmation_date"], utc=True).le(row.timestamp)]
        supports = known.loc[known["pivot_type"].eq("SWING_LOW") & known["price"].le(row.Close), "price"]
        resistances = known.loc[known["pivot_type"].eq("SWING_HIGH") & known["price"].ge(row.Close), "price"]
        signals.append({
            "signal_date": row.timestamp, "Close": row.Close,
            "known_support": supports.max() if not supports.empty else np.nan,
            "known_resistance": resistances.min() if not resistances.empty else np.nan,
            "nearest_support_distance": row.Close / supports.max() - 1 if not supports.empty else np.nan,
            "nearest_resistance_distance": resistances.min() / row.Close - 1 if not resistances.empty else np.nan,
        })
    signal_frame = pd.DataFrame(signals)
    prior_support = signal_frame["known_support"].shift(1)
    prior_resistance = signal_frame["known_resistance"].shift(1)
    prior_close = signal_frame["Close"].shift(1)
    signal_frame["structure_event"] = np.select(
        [prior_support.notna() & prior_close.ge(prior_support) & signal_frame["Close"].lt(prior_support), prior_resistance.notna() & prior_close.le(prior_resistance) & signal_frame["Close"].gt(prior_resistance)],
        ["KNOWN_SUPPORT_BREAK", "KNOWN_RESISTANCE_BREAK"], default="NO_EVENT",
    )
    panel = attach_outcomes(signal_frame, bars, config)
    rows = []
    for feature_id in ("nearest_support_distance", "nearest_resistance_distance"):
        for horizon in PRIMARY_HORIZONS:
            sample = panel.loc[panel["horizon_days"].eq(horizon)].dropna(subset=[feature_id, "forward_return"]).rename(columns={feature_id: "research_feature_value"})
            fit = _hac_fit(sample, horizon)
            rows.append({
                "analysis_type": "KNOWN_LEVEL_PROXIMITY", "feature_or_event": feature_id, "horizon_days": horizon,
                "n": len(sample), "coefficient": fit["coefficient"], "mean_return": sample["forward_return"].mean(),
                "median_return": sample["forward_return"].median(), "positive_rate": sample["forward_return"].gt(0).mean(),
                "status": fit["model_status"], "lookahead_prevented": True, "evidence_role": "SECONDARY_DIAGNOSTIC",
            })
    events = panel.loc[~panel["structure_event"].eq("NO_EVENT")]
    for (event, horizon), sample in events.groupby(["structure_event", "horizon_days"], sort=True):
        rows.append({
            "analysis_type": "KNOWN_LEVEL_BREAK_TRANSITION", "feature_or_event": event, "horizon_days": horizon,
            "n": len(sample), "coefficient": np.nan, "mean_return": sample["forward_return"].mean(),
            "median_return": sample["forward_return"].median(), "positive_rate": sample["forward_return"].gt(0).mean(),
            "status": "DESCRIPTIVE_ONLY", "lookahead_prevented": True, "evidence_role": "SECONDARY_DIAGNOSTIC",
        })
    rows.extend([
        {"analysis_type": "FIBONACCI", "feature_or_event": "OBJECTIVE_LATEST_CONFIRMED_OPPOSITE_SWINGS", "horizon_days": np.nan, "n": 0, "coefficient": np.nan, "mean_return": np.nan, "median_return": np.nan, "positive_rate": np.nan, "status": "CURRENT_CONTEXT_ONLY_NO_FORCED_HISTORICAL_INFERENCE", "lookahead_prevented": True, "evidence_role": "DESCRIPTIVE_CONTEXT"},
        {"analysis_type": "TRENDLINE", "feature_or_event": "TWO_LATEST_CONFIRMED_SAME_TYPE_SWINGS", "horizon_days": np.nan, "n": 0, "coefficient": np.nan, "mean_return": np.nan, "median_return": np.nan, "positive_rate": np.nan, "status": "CURRENT_CONTEXT_ONLY_SPARSE_UNSTABLE_HISTORY", "lookahead_prevented": True, "evidence_role": "DESCRIPTIVE_CONTEXT"},
    ])
    return pd.DataFrame(rows)


def current_operational_status(full_bars: pd.DataFrame, config: Mapping[str, Any]) -> dict[str, Any]:
    source_max = pd.to_datetime(full_bars["timestamp"], utc=True).max()
    run = pd.Timestamp.now(tz="UTC")
    age_days = (run - source_max).total_seconds() / 86400
    if age_days <= float(config["operational_freshness"]["eod_current_max_calendar_days"]):
        freshness, status = "EOD_CURRENT", "READY"
    elif age_days <= float(config["operational_freshness"]["delayed_max_calendar_days"]):
        freshness, status = "DELAYED", "DELAYED"
    else:
        freshness, status = "STALE", "STALE_NO_CURRENT_BAR_SOURCE"
    return {
        "asset": "NQ", "symbol": "NQ=F", "source_max_timestamp": source_max.isoformat(),
        "historical_research_snapshot_as_of": source_max.isoformat(), "current_run_timestamp": run.isoformat(),
        "data_age_calendar_days": age_days, "freshness_status": freshness, "operational_status": status,
        "source_role": "HISTORICAL_CONTINUOUS_AUXILIARY", "live_current_claim": False,
        "incremental_update_ready": True, "automatic_update_architecture_ready": True,
        "manual_refresh_required_by_final_architecture": False,
    }


def options_history_audit(config: Mapping[str, Any]) -> pd.DataFrame:
    rows = []
    root = ROOT / config["options"]["archive_root"]
    for asset in config["options"]["assets"]:
        files = sorted(path for path in (root / asset).glob("**/*") if path.is_file()) if (root / asset).exists() else []
        chain_rows = 0
        expiries: set[str] = set()
        timestamps: list[pd.Timestamp] = []
        providers: set[str] = set()
        valid_snapshots = 0
        for path in files:
            try:
                if path.suffix.lower() == ".csv":
                    frame = pd.read_csv(path)
                elif path.suffix.lower() == ".parquet":
                    frame = pd.read_parquet(path)
                elif path.suffix.lower() == ".json":
                    frame = pd.read_json(path)
                else:
                    continue
            except Exception:
                continue
            required = {"asset", "underlying_contract", "option_expiry", "event_time", "received_at"}
            if not required.issubset(frame.columns) or not frame["asset"].astype(str).str.upper().eq(asset).all():
                continue
            valid_snapshots += 1
            chain_rows += len(frame)
            expiries.update(frame["option_expiry"].dropna().astype(str))
            timestamps.extend(pd.to_datetime(frame["event_time"], errors="coerce", utc=True).dropna().tolist())
            if "provider" in frame:
                providers.update(frame["provider"].dropna().astype(str))
        sufficient = chain_rows > 0 and bool(timestamps) and valid_snapshots > 0
        rows.append({
            "asset": asset, "history_status": "LIMITED_HISTORY_REQUIRES_PIT_VALIDATION" if sufficient else "DEFERRED_LICENSE_REQUIRED",
            "first_timestamp": min(timestamps).isoformat() if timestamps else None,
            "last_timestamp": max(timestamps).isoformat() if timestamps else None,
            "snapshot_count": valid_snapshots, "unique_expiries": len(expiries), "chain_rows": chain_rows,
            "pit_defensible": False, "provider": "|".join(sorted(providers)) if providers else None,
            "license_entitlement_status": "LICENSE_REQUIRED", "empirical_research_allowed": False,
            "governed_locations_audited": "data/update_cache/options/<ASSET>|analysis/nq/results/part4/pass1",
            "etf_or_index_substitution_used": False,
        })
    return pd.DataFrame(rows)


def options_preregistration(config: Mapping[str, Any]) -> pd.DataFrame:
    direction = {"put_call_volume_ratio", "put_call_oi_ratio", "atm_iv_change", "skew_25d", "skew_change", "call_oi_concentration_near_price", "put_oi_concentration_near_price", "nearest_major_call_oi_distance", "nearest_major_put_oi_distance", "expiry_oi_concentration"}
    volatility = {"atm_iv", "atm_iv_change", "iv_term_slope", "skew_25d", "implied_expected_move"}
    return pd.DataFrame([
        {
            "feature_id": feature, "research_status": "CANDIDATE_UNVALIDATED",
            "direction_tail_target": feature in direction, "volatility_calibration_target": feature in volatility,
            "asset_models": "NQ|GC|SI|CL|NG", "model_weight_assigned": False,
            "requires_real_pit_licensed_history": True,
            "interpretation": "IMPLIED_DISPERSION_NOT_DIRECTIONAL_MEAN" if feature == "implied_expected_move" else "UNVALIDATED_FUTURE_MODEL_INPUT",
            "assumption_dependent": False, "etf_index_substitution_permitted": False,
        }
        for feature in config["options"]["candidate_features"]
    ])


def _hash(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _finding_status(relationships: pd.DataFrame, horizon: int) -> str:
    selected = relationships.loc[relationships["horizon_days"].eq(horizon) & relationships["reliable_sample"]]
    if selected.empty:
        return "NO_RELIABLE_PRIMARY_TESTS"
    return "GLOBAL_FDR_SUPPORTED_HISTORICAL_ASSOCIATIONS_PRESENT" if selected["global_fdr_significant"].any() else "NO_GLOBAL_FDR_SIGNIFICANT_HISTORICAL_ASSOCIATIONS"


def _render_report(handoff: Mapping[str, Any]) -> str:
    return "\n".join([
        "# NQ Part 4 — Technical and Options Research", "",
        "## Scope", "",
        "This report evaluates historical technical associations from preregistered completed-bar features. It does not create a score, scenario, recommendation, trade plan, monthly forecast, causal claim, alpha claim, or exact futures P&L.", "",
        "## Technical confirmatory family", "",
        f"The frozen family contains 15 features × 5D/10D/20D = {handoff['technical_primary_test_count']} tests. One global BH-FDR family controls confirmatory evidence; within-family q-values are diagnostic only. Completed date-T bars enter at the first NQ close strictly after T. All exits end by 2025-12-31.", "",
        "The 20D target is labeled `MONTHLY_APPROXIMATION_HORIZON`; it is evidence infrastructure for later integration, not a monthly expected-return or expected-price forecast.", "",
        "## Findings", "",
        f"Globally FDR-significant primary associations: {handoff['technical_global_fdr_significant_count']}. Stability, roll exclusion, deterministic non-overlap, weekly thinning, and frozen-regime diagnostics remain separate from the global significance rule.", "",
        "Candlesticks, state transitions, breakout transitions, H&S geometry, confirmed support/resistance, Fibonacci, and trendlines are exploratory or descriptive. Pivot-based structures never enter before confirmation dates.", "",
        "## Current-state semantics", "",
        f"The tracked source ends at {handoff['historical_research_snapshot_as_of']}; operational status is `{handoff['current_operational_technical_status']}` with freshness `{handoff['current_technical_data_freshness']}`. It is not labeled live current.", "",
        "## Futures options", "",
        "No legally accessible PIT-defensible futures-options history was found. Options empirical research is `DEFERRED_LICENSE_REQUIRED`. The 13-feature future contract remains preregistered for NQ, GC, SI, CL, and NG without ETF/index substitution, synthetic chains, dealer-position assumptions, or fabricated IV/OI/volume/Greeks.", "",
        "## Handoff", "",
        f"Ready for Part 5 integration: `{str(handoff['ready_for_part5_integration']).lower()}`. Ready for Part 6 validation: `{str(handoff['ready_for_part6_validation']).lower()}`. Walk-forward/OOS validation remains required before stronger language.", "",
    ])


def run_part4_pass2(config_path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    config = load_config(config_path)
    assert_frozen_upstream(config)
    output_dir = ROOT / config["outputs"]["directory"]
    cache_dir = ROOT / config["outputs"]["cache_directory"]
    output_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    features, coverage, common, full_bars, quality_audit = build_feature_panel(config)
    _, research_bars, _ = _research_bars(config)
    panel = attach_outcomes(features, research_bars, config)
    relationships = primary_relationships(panel, config)
    fdr = relationships[["feature_id", "family", "horizon_days", "p_value", "global_q_value", "within_family_q_value", "reliable_sample", "global_fdr_significant"]].copy()
    fdr["global_family_member"] = fdr["reliable_sample"]
    fdr["within_family_q_diagnostic_only"] = True
    quintiles = quintile_summary(panel, config)
    stability = rolling_stability(panel, config)
    roll = roll_sensitivity(panel, relationships, config)
    nonoverlap = nonoverlap_sensitivity(panel, relationships)
    weekly = weekly_thinned_sensitivity(panel, relationships)
    regimes = regime_conditioned(panel, config)
    context = _context_panel(common, research_bars, config)
    states = state_transition_summary(context)
    breakouts = breakout_summary(context)
    candles = candlestick_summary(context, config)
    charts = chart_pattern_summary(common)
    structures = structure_summary(common, research_bars, config)
    operational = current_operational_status(full_bars, config)
    options_audit = options_history_audit(config)
    options_contract = options_preregistration(config)
    options_status = pd.DataFrame([
        {"component": "OPTIONS_EMPIRICAL_RESEARCH", "status": "DEFERRED_LICENSE_REQUIRED", "empirical_research_performed": False, "details": "No real PIT-defensible licensed history found."},
        {"component": "FUTURE_RESEARCH_CONTRACT", "status": "PREREGISTERED_CANDIDATE_UNVALIDATED", "empirical_research_performed": False, "details": "Direction/tail and volatility-calibration questions frozen for 13 features."},
        {"component": "TECHNICAL_OPTIONS_INTERFACE", "status": "PROXIMITY_ONLY_UNVALIDATED", "empirical_research_performed": False, "details": "Call OI is not resistance and put OI is not support without validation."},
    ])

    frames = {
        "technical_feature_coverage.csv": coverage,
        "technical_primary_relationship_summary.csv": relationships,
        "technical_primary_fdr_summary.csv": fdr,
        "technical_feature_value_diagnostics.csv": feature_value_diagnostics(features),
        "technical_secondary_horizon_summary.csv": secondary_horizon_summary(panel),
        "technical_quintile_summary.csv": quintiles,
        "technical_rolling_stability_summary.csv": stability,
        "technical_roll_sensitivity_summary.csv": roll,
        "technical_nonoverlap_sensitivity.csv": nonoverlap,
        "technical_weekly_thinned_sensitivity.csv": weekly,
        "technical_regime_conditioned_summary.csv": regimes,
        "technical_state_transition_summary.csv": states,
        "technical_breakout_event_summary.csv": breakouts,
        "technical_candlestick_event_summary.csv": candles,
        "technical_chart_pattern_summary.csv": charts,
        "technical_structure_summary.csv": structures,
        "options_history_audit.csv": options_audit,
        "options_research_preregistration.csv": options_contract,
        "options_research_status.csv": options_status,
    }
    for filename, frame in frames.items():
        atomic_csv(frame, output_dir / filename)
    atomic_json(operational, output_dir / "technical_current_operational_status.json")
    features.to_parquet(cache_dir / "technical_feature_panel.parquet", index=False, compression="zstd")
    panel.to_parquet(cache_dir / "technical_outcome_panel.parquet", index=False, compression="zstd")
    # Remove obsolete uncompressed caches created by earlier development runs.
    for obsolete in (cache_dir / "technical_feature_panel.csv", cache_dir / "technical_outcome_panel.csv"):
        obsolete.unlink(missing_ok=True)

    significant = relationships.loc[relationships["global_fdr_significant"]]
    options_history = dict(zip(options_audit["asset"], options_audit["history_status"]))
    pass1 = json.loads((ROOT / "analysis/nq/results/part4/pass1/part4_pass1_handoff.json").read_text(encoding="utf-8"))
    roll_warnings = roll.loc[roll["material_change"]]
    nonoverlap_warnings = nonoverlap.loc[~nonoverlap["sign_preserved"]]
    weekly_warnings = weekly.loc[~weekly["sign_preserved"]]
    regime_low_samples = regimes.loc[regimes["sample_status"].eq("LOW_REGIME_SAMPLE")]
    handoff = {
        "part": 4, "pass": 2, "status": "COMPLETE", "as_of": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "research_start": str(config["research_sample"]["start"]), "research_end": str(config["research_sample"]["end"]), "oos_start": str(config["research_sample"]["oos_start"]),
        "price_source": config["price"]["source"], "price_source_role": config["price"]["source_role"], "valid_for_exact_futures_pnl": False,
        "technical_input_quality_audit": quality_audit,
        "technical_primary_feature_count_planned": len(PRIMARY_FEATURE_IDS), "technical_primary_feature_count_available": int(coverage["availability_status"].eq("AVAILABLE").sum()),
        "technical_primary_horizons": list(PRIMARY_HORIZONS), "technical_primary_test_count": len(relationships), "technical_reliable_test_count": int(relationships["reliable_sample"].sum()),
        "technical_global_fdr_significant_count": len(significant),
        "technical_global_fdr_significant_relationships": significant[["feature_id", "horizon_days", "coefficient", "global_q_value"]].to_dict("records"),
        "technical_5d_significant_count": int(significant["horizon_days"].eq(5).sum()), "technical_10d_significant_count": int(significant["horizon_days"].eq(10).sum()), "technical_20d_significant_count": int(significant["horizon_days"].eq(20).sum()),
        "technical_5d_findings_status": _finding_status(relationships, 5), "technical_10d_findings_status": _finding_status(relationships, 10), "technical_20d_findings_status": _finding_status(relationships, 20),
        "monthly_approximation_horizon": 20, "monthly_technical_evidence_status": _finding_status(relationships, 20),
        "technical_stability_warning_count": int(stability["stability_status"].eq("STABILITY_WARNING").sum()),
        "technical_roll_warning_count": len(roll_warnings), "technical_nonoverlap_warning_count": len(nonoverlap_warnings),
        "technical_weekly_thinned_warning_count": len(weekly_warnings), "technical_regime_low_sample_count": len(regime_low_samples),
        "technical_stability_status": "COMPLETE_WITH_WARNINGS" if stability["stability_status"].eq("STABILITY_WARNING").any() else "COMPLETE_STABLE",
        "technical_roll_sensitivity_status": "COMPLETE_WITH_WARNINGS" if len(roll_warnings) else "COMPLETE_NO_MATERIAL_WARNINGS",
        "technical_nonoverlap_sensitivity_status": "COMPLETE_WITH_SIGN_WARNINGS" if len(nonoverlap_warnings) else "COMPLETE_SIGN_PRESERVED",
        "technical_weekly_thinned_sensitivity_status": "COMPLETE_WITH_SIGN_WARNINGS" if len(weekly_warnings) else "COMPLETE_SIGN_PRESERVED",
        "technical_regime_conditioned_status": "COMPLETE_WITH_LOW_SAMPLE_CELLS" if len(regime_low_samples) else "COMPLETE",
        "technical_state_research_status": "COMPLETE_PERSISTENT_AND_TRANSITION_SAMPLES_SEPARATED",
        "candlestick_research_status": "COMPLETE_EXPLORATORY_SEPARATE_BH_FDR",
        "breakout_research_status": "COMPLETE_TRANSITION_EVENTS_ONLY",
        "chart_pattern_research_status": "INSUFFICIENT_SAMPLE_NO_FORCED_INFERENCE",
        "support_resistance_research_status": "COMPLETE_CONFIRMED_LEVELS_SECONDARY_DIAGNOSTIC",
        "fibonacci_research_status": "CURRENT_CONTEXT_ONLY_OBJECTIVE_CONFIRMED_ANCHORS",
        "trendline_research_status": "CURRENT_CONTEXT_ONLY_CONFIRMED_ANCHORS",
        "historical_research_snapshot_as_of": operational["historical_research_snapshot_as_of"],
        "current_operational_technical_status": operational["operational_status"], "current_technical_data_freshness": operational["freshness_status"],
        "incremental_update_ready": True,
        "options_engine_status": pass1["options_engine_status"], "options_empirical_research_status": "DEFERRED_LICENSE_REQUIRED",
        "options_history_status_by_asset": options_history, "options_research_preregistered": True, "options_candidate_feature_count": len(options_contract),
        "options_future_research_contract_status": "PREREGISTERED_CANDIDATE_UNVALIDATED",
        "nq_options_current_status": pass1["nq_options_current_snapshot_status"], "cqg_options_status": pass1["cqg_options_status"], "cme_options_status": pass1["cme_options_status"], "yahoo_options_status": pass1["yahoo_options_status"],
        "technical_options_interface_ready": True, "technical_options_interface_status": "PROXIMITY_ONLY_UNVALIDATED", "options_archive_ready": True,
        "options_archive_status": "READY_GITIGNORED_TIMESTAMPED",
        "2026_outcomes_included": False, "technical_relationship_research_performed": True, "options_empirical_research_performed": False,
        "technical_score_generated": False, "options_score_generated": False, "scenario_generated": False,
        "directional_recommendation_generated": False, "trade_plan_generated": False, "monthly_forecast_generated": False,
        "ready_for_part5_integration": True, "ready_for_part6_validation": True,
        "local_rerun_required": False, "exact_local_command": "python scripts/run_nq_part4_pass2.py",
    }
    atomic_json(handoff, output_dir / "part4_pass2_handoff.json")
    report_path = ROOT / config["outputs"]["report"]
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(_render_report(handoff), encoding="utf-8")
    input_paths = [config_path, ROOT / config["frozen_pass1_config"], ROOT / config["price"]["path"], ROOT / config["regime"]["path"], ROOT / "analysis/nq/results/part4/pass1/part4_pass1_handoff.json"]
    outputs = [path for path in output_dir.iterdir() if path.is_file() and path.name != "part4_pass2_manifest.json"] + [report_path]
    manifest = {
        "part": 4, "pass": 2, "branch": "NASDAQ100", "required_head": config["required_head"],
        "git_commit_at_run": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip(),
        "run_timestamp": handoff["as_of"], "primary_feature_ids": list(PRIMARY_FEATURE_IDS), "primary_horizons": list(PRIMARY_HORIZONS),
        "global_fdr_family_size_maximum": 45, "2026_outcomes_included": False,
        "options_mock_data_used_in_empirical_outputs": False, "raw_options_chain_committed": False,
        "input_hashes": {str(path.relative_to(ROOT)): _hash(path) for path in input_paths},
        "output_hashes": {str(path.relative_to(ROOT)): _hash(path) for path in sorted(outputs)},
    }
    atomic_json(manifest, output_dir / "part4_pass2_manifest.json")
    return {"handoff": handoff, "relationships": relationships, "manifest": manifest}
