"""NQ Part 1 frozen-regime relationship research.

The module is deliberately descriptive.  It consumes immutable monthly regime
labels and never emits a trading position, recommendation, or strategy return.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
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

from src.analysis.conditional_returns import EXPECTED_LABEL_COUNTS, prepare_prices


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config" / "nq_part1_v1.yaml"
REQUIRED_REGIMES = tuple(EXPECTED_LABEL_COUNTS)
REQUIRED_HORIZONS = (1, 3, 5, 10, 20)
PRICE_MODE_PROVISIONAL = "provisional_auxiliary"
PRICE_MODE_AUTHORITATIVE = "authoritative_contracts"
SENSITIVITY_SAMPLES = (
    "ALL",
    "EXCLUDE_RETURN_SUSPECTS",
    "EXCLUDE_RETURN_OR_VOLUME_SUSPECTS",
)


class Part1Error(RuntimeError):
    """Part 1 cannot proceed without violating its frozen governance rules."""


@dataclass(frozen=True)
class PriceSource:
    mode: str
    path: Path
    price_column: str
    price_source: str
    price_source_role: str
    authoritative: bool
    research_status: str


def load_part1_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if config.get("schema_version") != 1 or config.get("part") != 1:
        raise Part1Error("Part 1 config must have schema_version=1 and part=1")
    horizons = tuple(int(value) for value in config["returns"]["horizons_trading_days"])
    if horizons != REQUIRED_HORIZONS:
        raise Part1Error(f"Part 1 horizons must remain {REQUIRED_HORIZONS}")
    research_end = date.fromisoformat(str(config["research_sample"]["end"]))
    oos_start = date.fromisoformat(str(config["research_sample"]["oos_start"]))
    if research_end >= oos_start or oos_start.year != 2026:
        raise Part1Error("2026 must remain outside the Part 1 research sample")
    if config["continuous_macro_state"]["status"] != "DEFERRED_UNAVAILABLE":
        raise Part1Error("This version only supports the documented deferred macro-state path")
    return config


def resolve_price_source(config: Mapping[str, Any], price_mode: str) -> PriceSource:
    normalized = price_mode.strip().lower()
    modes = config["price_modes"]
    if normalized not in modes:
        raise Part1Error(f"unsupported price mode: {price_mode}")
    raw = modes[normalized]
    source = PriceSource(
        mode=normalized,
        path=(ROOT / raw["path"]).resolve(),
        price_column=str(raw["price_column"]),
        price_source=str(raw["price_source"]),
        price_source_role=str(raw["price_source_role"]),
        authoritative=bool(raw["authoritative"]),
        research_status=str(raw["research_status"]),
    )
    if normalized == PRICE_MODE_AUTHORITATIVE and not source.path.exists():
        raise Part1Error(
            "AUTHORITATIVE_CONTRACTS requested, but the configured authoritative "
            "continuous NQ file is missing; Yahoo fallback is prohibited"
        )
    if normalized == PRICE_MODE_PROVISIONAL and source.authoritative:
        raise Part1Error("provisional Yahoo mode cannot be marked authoritative")
    if not source.path.exists():
        raise Part1Error(f"configured price file is missing: {source.path}")
    return source


def load_frozen_regimes(config: Mapping[str, Any]) -> pd.DataFrame:
    path = ROOT / config["research_sample"]["regime_source"]
    frame = pd.read_csv(path, encoding="utf-8-sig")
    required = {"date", "run_id", "cluster", "regime"}
    missing = sorted(required.difference(frame.columns))
    if missing:
        raise Part1Error(f"frozen regime source missing columns: {missing}")
    result = frame.copy()
    result["date"] = pd.to_datetime(result["date"], errors="raise")
    start = pd.Timestamp(config["research_sample"]["start"])
    end = pd.Timestamp(config["research_sample"]["end"])
    result = result.loc[result["date"].between(start, end)].sort_values("date").reset_index(drop=True)
    if len(result) != int(config["research_sample"]["expected_regime_observations"]):
        raise Part1Error(f"expected 194 frozen regimes, found {len(result)}")
    counts = result["regime"].value_counts().to_dict()
    if counts != EXPECTED_LABEL_COUNTS:
        raise Part1Error(f"unexpected frozen regime counts: {counts}")
    if result["date"].dt.year.ge(2026).any():
        raise Part1Error("frozen research labels include 2026")
    return mark_regime_transitions(result)


def mark_regime_transitions(regimes: pd.DataFrame) -> pd.DataFrame:
    """Mark first observations after run changes without ordering cluster IDs."""

    required = {"date", "run_id", "regime"}
    missing = sorted(required.difference(regimes.columns))
    if missing:
        raise ValueError(f"regime frame missing columns: {missing}")
    result = regimes.sort_values("date").reset_index(drop=True).copy()
    changed = result["run_id"].ne(result["run_id"].shift(1))
    changed.iloc[0] = False
    result["transition_status"] = np.where(changed, "transition_month", "stable_month")
    result["from_regime"] = result["regime"].shift(1).where(changed)
    result["to_regime"] = result["regime"].where(changed)
    result["months_since_regime_start"] = result.groupby("run_id").cumcount()
    return result


def _suspect_dates(path: Path, ticker: str = "NQ=F") -> set[pd.Timestamp]:
    frame = pd.read_csv(path, encoding="utf-8-sig")
    required = {"ticker", "date"}
    if not required.issubset(frame.columns):
        raise Part1Error(f"roll metadata missing columns: {sorted(required - set(frame.columns))}")
    selected = frame.loc[frame["ticker"].eq(ticker), "date"]
    return set(pd.to_datetime(selected, errors="coerce").dropna().dt.normalize())


def compute_forward_observations(
    regimes: pd.DataFrame,
    prices: pd.DataFrame,
    *,
    horizons: Iterable[int],
    research_end: date,
    source: PriceSource,
    return_suspect_dates: set[pd.Timestamp] | None = None,
    volume_suspect_dates: set[pd.Timestamp] | None = None,
    maximum_entry_lag_days: int = 3,
) -> pd.DataFrame:
    """Build one row per frozen regime anchor and horizon.

    Prices after ``research_end`` are removed before any exit or path metric is
    selected, so a December 2025 anchor cannot consume a 2026 outcome.
    """

    horizon_values = tuple(int(value) for value in horizons)
    if horizon_values != REQUIRED_HORIZONS:
        raise ValueError(f"horizons must remain {REQUIRED_HORIZONS}")
    price = prepare_prices(prices)
    price = price.loc[price["date"].dt.date.le(research_end)].reset_index(drop=True)
    price_dates = pd.DatetimeIndex(price["date"])
    return_suspects = return_suspect_dates or set()
    volume_suspects = volume_suspect_dates or set()
    rows: list[dict[str, Any]] = []

    for signal in regimes.itertuples(index=False):
        signal_date = pd.Timestamp(signal.date)
        if signal_date.date() > research_end:
            raise Part1Error("2026 regime anchors are forbidden in Part 1")
        entry_position = int(price_dates.searchsorted(signal_date, side="right") - 1)
        entry_valid = entry_position >= 0
        entry_date = price_dates[entry_position] if entry_valid else pd.NaT
        entry_lag = int((signal_date - entry_date).days) if entry_valid else np.nan
        if entry_valid and entry_lag > maximum_entry_lag_days:
            entry_valid = False

        for horizon in horizon_values:
            exit_position = entry_position + horizon if entry_valid else -1
            outcome_valid = entry_valid and exit_position < len(price)
            exit_date = price_dates[exit_position] if outcome_valid else pd.NaT
            entry_close = float(price.iloc[entry_position]["Close"]) if entry_valid else np.nan
            exit_close = float(price.iloc[exit_position]["Close"]) if outcome_valid else np.nan
            nonpositive = bool(
                outcome_valid and (entry_close <= 0 or exit_close <= 0)
            )
            path = (
                price.iloc[entry_position + 1 : exit_position + 1]["Close"].astype(float)
                if outcome_valid
                else pd.Series(dtype=float)
            )
            forward_return = (
                float(exit_close / entry_close - 1.0)
                if outcome_valid and not nonpositive
                else np.nan
            )
            path_returns = path / entry_close - 1.0 if outcome_valid and entry_close > 0 else pd.Series(dtype=float)
            window_dates = (
                set(price_dates[entry_position : exit_position + 1].normalize())
                if outcome_valid
                else set()
            )
            rows.append(
                {
                    "signal_date": signal_date,
                    "run_id": int(signal.run_id),
                    "cluster_nominal_id": int(signal.cluster),
                    "regime": str(signal.regime),
                    "transition_status": str(signal.transition_status),
                    "from_regime": signal.from_regime,
                    "to_regime": signal.to_regime,
                    "months_since_regime_start": int(signal.months_since_regime_start),
                    "horizon_days": horizon,
                    "entry_date": entry_date,
                    "entry_lag_days": entry_lag,
                    "exit_date": exit_date,
                    "entry_close": entry_close,
                    "exit_close": exit_close,
                    "forward_return": forward_return,
                    "maximum_adverse_excursion": float(min(0.0, path_returns.min())) if not path_returns.empty else np.nan,
                    "maximum_favorable_excursion": float(max(0.0, path_returns.max())) if not path_returns.empty else np.nan,
                    "outcome_valid": bool(outcome_valid and not nonpositive),
                    "outcome_within_research_sample": bool(outcome_valid and pd.Timestamp(exit_date).date() <= research_end),
                    "nonpositive_price": nonpositive,
                    "return_roll_suspect": bool(window_dates & return_suspects),
                    "volume_roll_suspect": bool(window_dates & volume_suspects),
                    "price_source": source.price_source,
                    "price_source_role": source.price_source_role,
                    "authoritative": source.authoritative,
                    "research_status": source.research_status,
                    "path_metric_status": "AUTHORITATIVE" if source.authoritative else "PROVISIONAL_AUXILIARY",
                }
            )
    result = pd.DataFrame(rows).sort_values(["signal_date", "horizon_days"]).reset_index(drop=True)
    if len(result) != len(regimes) * len(horizon_values):
        raise Part1Error("forward observation grid is incomplete")
    valid_exits = pd.to_datetime(result["exit_date"], errors="coerce")
    if valid_exits.dt.year.ge(2026).any():
        raise Part1Error("2026 outcomes leaked into Part 1")
    return result


def _expected_shortfall(sample: pd.Series, level: float = 0.10) -> float:
    if sample.empty:
        return np.nan
    cutoff = sample.quantile(level)
    return float(sample.loc[sample <= cutoff].mean())


def _bootstrap_intervals(
    sample: pd.Series,
    *,
    iterations: int,
    confidence_level: float,
    seed: int,
    token: str,
) -> dict[str, float]:
    if sample.empty or iterations <= 0:
        return {
            "mean_ci_lower": np.nan,
            "mean_ci_upper": np.nan,
            "median_ci_lower": np.nan,
            "median_ci_upper": np.nan,
            "positive_rate_ci_lower": np.nan,
            "positive_rate_ci_upper": np.nan,
        }
    token_seed = int.from_bytes(sha256(token.encode("utf-8")).digest()[:8], "big")
    generator = np.random.default_rng(np.random.SeedSequence([seed, token_seed]))
    values = sample.to_numpy(dtype=float)
    draws = generator.choice(values, size=(iterations, len(values)), replace=True)
    alpha = 1.0 - confidence_level
    lower, upper = alpha / 2.0, 1.0 - alpha / 2.0
    statistics = {
        "mean": draws.mean(axis=1),
        "median": np.median(draws, axis=1),
        "positive_rate": (draws > 0).mean(axis=1),
    }
    result: dict[str, float] = {}
    for name, values_array in statistics.items():
        result[f"{name}_ci_lower"] = float(np.quantile(values_array, lower))
        result[f"{name}_ci_upper"] = float(np.quantile(values_array, upper))
    return result


def distribution_metrics(
    values: pd.Series,
    *,
    n_total: int,
    bootstrap_iterations: int,
    bootstrap_confidence: float,
    bootstrap_seed: int,
    bootstrap_token: str,
) -> dict[str, float | int]:
    sample = pd.to_numeric(values, errors="coerce").dropna()
    names = ("mean", "median", "standard_deviation", "p05", "p10", "p25", "p75", "p90", "p95", "positive_rate", "expected_shortfall_10", "worst_return", "best_return", "skew", "upside_tail", "downside_tail", "tail_asymmetry")
    if sample.empty:
        empty: dict[str, float | int] = {"n_total": int(n_total), "n_valid": 0}
        empty.update({name: np.nan for name in names})
        empty.update(_bootstrap_intervals(sample, iterations=0, confidence_level=bootstrap_confidence, seed=bootstrap_seed, token=bootstrap_token))
        return empty
    quantiles = sample.quantile([0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95])
    median = float(quantiles.loc[0.50])
    upside = float(quantiles.loc[0.90] - median)
    downside = float(median - quantiles.loc[0.10])
    metrics: dict[str, float | int] = {
        "n_total": int(n_total),
        "n_valid": int(len(sample)),
        "mean": float(sample.mean()),
        "median": median,
        "standard_deviation": float(sample.std(ddof=1)) if len(sample) > 1 else np.nan,
        "p05": float(quantiles.loc[0.05]),
        "p10": float(quantiles.loc[0.10]),
        "p25": float(quantiles.loc[0.25]),
        "p75": float(quantiles.loc[0.75]),
        "p90": float(quantiles.loc[0.90]),
        "p95": float(quantiles.loc[0.95]),
        "positive_rate": float((sample > 0).mean()),
        "expected_shortfall_10": _expected_shortfall(sample),
        "worst_return": float(sample.min()),
        "best_return": float(sample.max()),
        "skew": float(sample.skew()) if len(sample) > 2 else np.nan,
        "upside_tail": upside,
        "downside_tail": downside,
        "tail_asymmetry": upside - downside,
    }
    metrics.update(
        _bootstrap_intervals(
            sample,
            iterations=bootstrap_iterations,
            confidence_level=bootstrap_confidence,
            seed=bootstrap_seed,
            token=bootstrap_token,
        )
    )
    return metrics


def summarize_distributions(
    observations: pd.DataFrame,
    *,
    bootstrap_iterations: int,
    bootstrap_confidence: float,
    bootstrap_seed: int,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for horizon, base in observations.groupby("horizon_days", sort=True):
        unconditional = distribution_metrics(
            base["forward_return"],
            n_total=len(base),
            bootstrap_iterations=bootstrap_iterations,
            bootstrap_confidence=bootstrap_confidence,
            bootstrap_seed=bootstrap_seed,
            bootstrap_token=f"{horizon}|ALL",
        )
        for regime, group in [("All", base), *list(base.groupby("regime", sort=True))]:
            metrics = unconditional if regime == "All" else distribution_metrics(
                group["forward_return"],
                n_total=len(group),
                bootstrap_iterations=bootstrap_iterations,
                bootstrap_confidence=bootstrap_confidence,
                bootstrap_seed=bootstrap_seed,
                bootstrap_token=f"{horizon}|{regime}",
            )
            rows.append(
                {
                    "horizon_days": int(horizon),
                    "regime": regime,
                    **metrics,
                    "mean_minus_unconditional": float(metrics["mean"] - unconditional["mean"]),
                    "median_minus_unconditional": float(metrics["median"] - unconditional["median"]),
                    "positive_rate_minus_unconditional": float(metrics["positive_rate"] - unconditional["positive_rate"]),
                    "volatility_ratio_vs_unconditional": float(metrics["standard_deviation"] / unconditional["standard_deviation"]),
                    "expected_shortfall_difference": float(metrics["expected_shortfall_10"] - unconditional["expected_shortfall_10"]),
                    "price_source": base["price_source"].iloc[0],
                    "price_source_role": base["price_source_role"].iloc[0],
                    "authoritative": bool(base["authoritative"].iloc[0]),
                    "research_status": base["research_status"].iloc[0],
                }
            )
    return pd.DataFrame(rows).sort_values(["horizon_days", "regime"]).reset_index(drop=True)


def benjamini_hochberg(p_values: Iterable[float]) -> np.ndarray:
    """Return deterministic BH-FDR q-values while preserving input order."""

    values = np.asarray(list(p_values), dtype=float)
    result = np.full(len(values), np.nan)
    valid_positions = np.flatnonzero(np.isfinite(values))
    if len(valid_positions) == 0:
        return result
    valid = values[valid_positions]
    order = np.argsort(valid, kind="mergesort")
    ranked = valid[order]
    adjusted = ranked * len(ranked) / np.arange(1, len(ranked) + 1)
    adjusted = np.minimum.accumulate(adjusted[::-1])[::-1]
    adjusted = np.clip(adjusted, 0.0, 1.0)
    restored = np.empty_like(adjusted)
    restored[order] = adjusted
    result[valid_positions] = restored
    return result


def estimate_hac_effects(
    observations: pd.DataFrame,
    *,
    min_inference_n: int,
    confidence_level: float,
    fdr_alpha: float,
    hac_max_lags: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Estimate regime associations with a fixed monthly-anchor HAC lag."""

    if hac_max_lags < 0:
        raise ValueError("hac_max_lags must be non-negative")

    rows: list[dict[str, Any]] = []
    for horizon, base in observations.groupby("horizon_days", sort=True):
        valid = base.dropna(subset=["forward_return"]).copy()
        for regime in REQUIRED_REGIMES:
            indicator = valid["regime"].eq(regime).astype(float)
            n_regime = int(indicator.sum())
            n_complement = int(len(indicator) - n_regime)
            row: dict[str, Any] = {
                "horizon_days": int(horizon),
                "regime": regime,
                "reference": "all_other_regimes",
                "n_total": int(len(valid)),
                "n_regime": n_regime,
                "n_reference": n_complement,
                "hac_max_lags": int(hac_max_lags),
                "sample_status": "OK" if n_regime >= min_inference_n else "LOW_SAMPLE",
                "significance_reliable": bool(n_regime >= min_inference_n),
                "association_type": "historical_conditional_association",
            }
            if n_regime == 0 or n_complement == 0:
                row.update(coefficient=np.nan, standard_error=np.nan, t_stat=np.nan, raw_p_value=np.nan, confidence_interval_lower=np.nan, confidence_interval_upper=np.nan)
            else:
                design = sm.add_constant(indicator.rename("regime_indicator"), has_constant="add")
                model = sm.OLS(valid["forward_return"].astype(float), design).fit(
                    cov_type="HAC", cov_kwds={"maxlags": int(hac_max_lags)}
                )
                interval = model.conf_int(alpha=1.0 - confidence_level).loc["regime_indicator"]
                row.update(
                    coefficient=float(model.params["regime_indicator"]),
                    standard_error=float(model.bse["regime_indicator"]),
                    t_stat=float(model.tvalues["regime_indicator"]),
                    raw_p_value=float(model.pvalues["regime_indicator"]),
                    confidence_interval_lower=float(interval.iloc[0]),
                    confidence_interval_upper=float(interval.iloc[1]),
                )
            rows.append(row)
    effects = pd.DataFrame(rows).sort_values(["horizon_days", "regime"]).reset_index(drop=True)
    effects["fdr_q_value"] = benjamini_hochberg(effects["raw_p_value"])
    effects["fdr_significant"] = effects["fdr_q_value"].le(fdr_alpha) & effects["significance_reliable"]
    fdr = effects[["horizon_days", "regime", "n_regime", "sample_status", "raw_p_value", "fdr_q_value", "fdr_significant"]].copy()
    fdr.insert(0, "test_family", "four_regimes_x_five_horizons")
    return effects, fdr


def summarize_transitions(observations: pd.DataFrame, *, min_pair_n: int) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []

    def add_row(horizon: int, level: str, label: str, group: pd.DataFrame, from_regime: object = "", to_regime: object = "") -> None:
        sample = pd.to_numeric(group["forward_return"], errors="coerce").dropna()
        rows.append(
            {
                "horizon_days": horizon,
                "analysis_level": level,
                "transition_status": label,
                "from_regime": from_regime,
                "to_regime": to_regime,
                "n_total": len(group),
                "n_valid": len(sample),
                "mean": float(sample.mean()) if not sample.empty else np.nan,
                "median": float(sample.median()) if not sample.empty else np.nan,
                "positive_rate": float((sample > 0).mean()) if not sample.empty else np.nan,
                "standard_deviation": float(sample.std(ddof=1)) if len(sample) > 1 else np.nan,
                "expected_shortfall_10": _expected_shortfall(sample),
                "sample_status": "OK" if len(sample) >= min_pair_n else "LOW_SAMPLE",
                "research_status": group["research_status"].iloc[0] if not group.empty else "PROVISIONAL",
            }
        )

    for horizon, base in observations.groupby("horizon_days", sort=True):
        for status in ("transition_month", "stable_month"):
            add_row(int(horizon), "OVERALL", status, base.loc[base["transition_status"].eq(status)])
        transitions = base.loc[base["transition_status"].eq("transition_month")]
        for (from_regime, to_regime), group in transitions.groupby(["from_regime", "to_regime"], sort=True, dropna=True):
            add_row(int(horizon), "PAIR", "transition_month", group, from_regime, to_regime)
    return pd.DataFrame(rows).sort_values(["horizon_days", "analysis_level", "from_regime", "to_regime", "transition_status"]).reset_index(drop=True)


def summarize_roll_sensitivity(
    observations: pd.DataFrame,
    *,
    thresholds: Mapping[str, float],
) -> pd.DataFrame:
    masks = {
        "ALL": pd.Series(True, index=observations.index),
        "EXCLUDE_RETURN_SUSPECTS": ~observations["return_roll_suspect"],
        "EXCLUDE_RETURN_OR_VOLUME_SUSPECTS": ~(observations["return_roll_suspect"] | observations["volume_roll_suspect"]),
    }
    rows: list[dict[str, Any]] = []
    for sample_name in SENSITIVITY_SAMPLES:
        selected = observations.loc[masks[sample_name]]
        for horizon, base in selected.groupby("horizon_days", sort=True):
            for regime, group in [("All", base), *list(base.groupby("regime", sort=True))]:
                values = pd.to_numeric(group["forward_return"], errors="coerce").dropna()
                rows.append(
                    {
                        "sample": sample_name,
                        "horizon_days": int(horizon),
                        "regime": regime,
                        "n_total": len(group),
                        "n_valid": len(values),
                        "mean": float(values.mean()) if not values.empty else np.nan,
                        "median": float(values.median()) if not values.empty else np.nan,
                        "positive_rate": float((values > 0).mean()) if not values.empty else np.nan,
                        "standard_deviation": float(values.std(ddof=1)) if len(values) > 1 else np.nan,
                        "expected_shortfall_10": _expected_shortfall(values),
                    }
                )
    result = pd.DataFrame(rows)
    reference = result.loc[result["sample"].eq("ALL"), ["horizon_days", "regime", "mean", "median", "positive_rate", "expected_shortfall_10"]].rename(columns={name: f"all_{name}" for name in ("mean", "median", "positive_rate", "expected_shortfall_10")})
    result = result.merge(reference, on=["horizon_days", "regime"], how="left", validate="many_to_one")
    for name in ("mean", "median", "positive_rate", "expected_shortfall_10"):
        result[f"{name}_change_vs_all"] = result[name] - result[f"all_{name}"]
    result["material_change"] = (
        result["mean_change_vs_all"].abs().ge(float(thresholds["absolute_mean_change"]))
        | result["positive_rate_change_vs_all"].abs().ge(float(thresholds["absolute_positive_rate_change"]))
        | result["expected_shortfall_10_change_vs_all"].abs().ge(float(thresholds["absolute_expected_shortfall_change"]))
    )
    result.loc[result["sample"].eq("ALL"), "material_change"] = False
    result["research_status"] = observations["research_status"].iloc[0]
    return result.sort_values(["horizon_days", "regime", "sample"]).reset_index(drop=True)


def rolling_stability(
    observations: pd.DataFrame,
    regimes: pd.DataFrame,
    *,
    window_months: int,
    step_months: int,
    min_regime_observations: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    anchors = regimes.sort_values("date")["date"].reset_index(drop=True)
    rows: list[dict[str, Any]] = []
    for start_index in range(0, len(anchors) - window_months + 1, step_months):
        window_dates = anchors.iloc[start_index : start_index + window_months]
        window_start, window_end = window_dates.iloc[0], window_dates.iloc[-1]
        selected = observations.loc[observations["signal_date"].between(window_start, window_end)]
        for horizon, base in selected.groupby("horizon_days", sort=True):
            unconditional_median = pd.to_numeric(base["forward_return"], errors="coerce").median()
            for regime in REQUIRED_REGIMES:
                group = base.loc[base["regime"].eq(regime)]
                values = pd.to_numeric(group["forward_return"], errors="coerce").dropna()
                if len(values) < min_regime_observations:
                    continue
                rows.append(
                    {
                        "window_start": window_start,
                        "window_end": window_end,
                        "regime": regime,
                        "horizon_days": int(horizon),
                        "n": len(values),
                        "mean": float(values.mean()),
                        "median": float(values.median()),
                        "positive_rate": float((values > 0).mean()),
                        "unconditional_median": float(unconditional_median),
                        "median_minus_window_unconditional": float(values.median() - unconditional_median),
                    }
                )
    windows = pd.DataFrame(rows)
    summary_rows: list[dict[str, Any]] = []
    if not windows.empty:
        for (regime, horizon), group in windows.groupby(["regime", "horizon_days"], sort=True):
            effects = group["median_minus_window_unconditional"]
            positive_fraction = float(effects.gt(0).mean())
            direction_consistency = max(positive_fraction, 1.0 - positive_fraction)
            summary_rows.append(
                {
                    "regime": regime,
                    "horizon_days": int(horizon),
                    "valid_windows": len(group),
                    "direction_consistency": direction_consistency,
                    "fraction_above_unconditional_median": positive_fraction,
                    "effect_size_dispersion": float(effects.std(ddof=1)) if len(effects) > 1 else np.nan,
                    "stability_status": "STABLE_DIRECTION" if direction_consistency >= 0.75 and len(group) >= 3 else "LIMITED_OR_UNSTABLE",
                }
            )
    return windows.sort_values(["window_start", "horizon_days", "regime"]).reset_index(drop=True), pd.DataFrame(summary_rows).sort_values(["horizon_days", "regime"]).reset_index(drop=True)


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


def _write_json(value: Any, path: Path) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, default=str, ensure_ascii=False) + "\n", encoding="utf-8")


def _write_csv(frame: pd.DataFrame, path: Path) -> None:
    frame.to_csv(path, index=False, encoding="utf-8", lineterminator="\n")


def _research_findings(summary: pd.DataFrame, primary_horizons: Iterable[int]) -> list[str]:
    findings: list[str] = []
    selected = summary.loc[summary["horizon_days"].isin(primary_horizons) & summary["regime"].ne("All")]
    for row in selected.itertuples(index=False):
        findings.append(
            f"{row.regime} at {row.horizon_days}D: mean {row.mean:.4f}, median {row.median:.4f}, "
            f"positive rate {row.positive_rate:.3f}, volatility {row.standard_deviation:.4f}, "
            f"ES10 {row.expected_shortfall_10:.4f} (n={row.n_valid}; continuous auxiliary source)."
        )
    return findings


def _render_report(
    *,
    source: PriceSource,
    config: Mapping[str, Any],
    summary: pd.DataFrame,
    effects: pd.DataFrame,
    transitions: pd.DataFrame,
    sensitivity: pd.DataFrame,
    stability_summary: pd.DataFrame,
) -> str:
    primary = config["returns"]["primary_tactical_horizons"]
    significant = effects.loc[effects["fdr_significant"]]
    transition_overall = transitions.loc[transitions["analysis_level"].eq("OVERALL")]
    material = sensitivity.loc[sensitivity["material_change"]]
    unstable = stability_summary.loc[stability_summary["stability_status"].ne("STABLE_DIRECTION")] if not stability_summary.empty else stability_summary
    lines = [
        "# NQ Part 1 — Macro Regime × NQ Historical Relationship",
        "",
        "> **CONTINUOUS AUXILIARY RESEARCH SOURCE.** Yahoo `NQ=F` is acceptable for this Part 1 historical relationship study. It is not valid for exact futures execution/P&L, and this is not a trading recommendation.",
        "",
        "## 1. Objective",
        "",
        "Describe how subsequent NQ close-to-close returns varied across immutable frozen Macro Regime labels without changing or refitting the macro baseline.",
        "",
        "## 2. Data & methodology",
        "",
        f"- Price source: `{source.price_source}`; role `{source.price_source_role}`; authoritative `{str(source.authoritative).lower()}`.",
        f"- Research anchors: `{config['research_sample']['start']}` through `{config['research_sample']['end']}`; every 2026 outcome is excluded.",
        "- Horizons: 1, 3, 5, 10 and 20 trading days; 5D/10D are preregistered primary tactical horizons.",
        f"- Inference: one-regime-versus-complement OLS with a fixed {config['inference']['hac_max_lags_monthly']}-lag HAC specification for monthly anchors; BH-FDR is applied across 20 regime × horizon tests.",
        f"- Bootstrap: {config['bootstrap']['iterations']} deterministic resamples for mean, median and positive-rate intervals.",
        "- Path risk uses EOD closes inside each forward window; it does not imply intraday execution.",
        "",
        "## 3. Important limitations",
        "",
        "Yahoo's continuous series is acceptable for this historical relationship research, with roll-sensitivity checks retained. It does not provide authoritative contract rolls, settlement, expiration, roll costs, or exact futures execution/P&L validation. Frozen labels are in-sample macro classifications, not walk-forward trading signals.",
        "",
        "## 4. Regime-conditioned return distributions",
        "",
    ]
    for finding in _research_findings(summary, primary):
        lines.append(f"- {finding}")
    lines.extend(
        [
            "",
            "No regime is ranked from mean return alone; the accompanying CSV retains dispersion, quantiles, downside tails, bootstrap intervals, and unconditional differences.",
            "",
            "## 5. Downside and tail behavior",
            "",
            "`regime_distribution_summary.csv` reports p05/p10, expected shortfall, worst outcomes, upside/downside tails and asymmetry. `regime_forward_return_observations.csv` reports continuous-source close-path MAE/MFE.",
            "",
            "## 6. Statistical inference + FDR",
            "",
            f"Reliable tests passing BH-FDR at {config['inference']['fdr_alpha']:.0%}: {len(significant)} of {len(effects)}. LOW_SAMPLE rows remain visible and are never presented as reliable significance.",
            "",
            "## 7. Regime transitions",
            "",
            f"The transition table contains {len(transition_overall)} overall horizon/status comparisons plus sparse from/to pairs. Pair rows below n={config['transitions']['min_pair_n']} are marked LOW_SAMPLE.",
            "",
            "## 8. Time stability",
            "",
            f"Five-year windows with 12-month steps produced {len(stability_summary)} regime/horizon stability summaries; {len(unstable)} are limited or directionally unstable under the preregistered rule.",
            "",
            "## 9. Roll sensitivity",
            "",
            f"Material roll-filter changes under preregistered thresholds: {len(material)} table rows. Suspect flags identify diagnostics, not confirmed roll events.",
            "",
            "## 10. Continuous macro-state results",
            "",
            "`DEFERRED_UNAVAILABLE`: historical state-score artifacts exist only as unversioned processed outputs outside the frozen snapshot. Consuming or rebuilding them here could silently refit or alter provenance, so no continuous-state statistics are reported.",
            "",
            "## 11. Research findings",
            "",
            "The CSV outputs complete Part 1 for the current continuous-price research framework. They document historical conditional associations and uncertainty without making exact futures execution/P&L claims.",
            "",
            "## 12. What Part 1 does NOT establish",
            "",
            "It does not establish causality, a directional forecast, optimal regime ranking, trade P/L, Sharpe, CAGR, entry/exit rules, position sizing, or a Long/Short policy.",
            "",
            "## 13. Individual-contract validation deferred to Part 6",
            "",
            "Individual NQ contracts may be added in Part 6 for execution P/L, rollover behavior, roll costs, transaction costs and contract-level backtest sensitivity. This validation is not a prerequisite for Part 2; the optional authoritative mode remains fail-closed and never falls back to Yahoo.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_part1(
    *,
    price_mode: str,
    research_end: date | None = None,
    config_path: Path = DEFAULT_CONFIG,
    output_dir: Path | None = None,
    report_path: Path | None = None,
    bootstrap_iterations: int | None = None,
    run_timestamp: str | None = None,
) -> dict[str, Any]:
    config = load_part1_config(config_path)
    configured_end = date.fromisoformat(str(config["research_sample"]["end"]))
    effective_end = research_end or configured_end
    if effective_end != configured_end:
        raise Part1Error(f"research_end must remain preregistered at {configured_end}")
    source = resolve_price_source(config, price_mode)
    regimes = load_frozen_regimes(config)
    prices = pd.read_csv(source.path, encoding="utf-8-sig")
    if source.price_column not in prices.columns:
        raise Part1Error(
            f"configured price column {source.price_column!r} is missing from {source.path}"
        )
    if source.price_column != "Close":
        prices = prices.rename(columns={source.price_column: "Close"})
    roll = config["roll_sensitivity"]
    observations = compute_forward_observations(
        regimes,
        prices,
        horizons=config["returns"]["horizons_trading_days"],
        research_end=effective_end,
        source=source,
        return_suspect_dates=_suspect_dates(ROOT / roll["return_suspects"]),
        volume_suspect_dates=_suspect_dates(ROOT / roll["volume_suspects"]),
        maximum_entry_lag_days=int(config["returns"]["maximum_entry_lag_calendar_days"]),
    )
    iterations = int(bootstrap_iterations if bootstrap_iterations is not None else config["bootstrap"]["iterations"])
    summary = summarize_distributions(
        observations,
        bootstrap_iterations=iterations,
        bootstrap_confidence=float(config["bootstrap"]["confidence_level"]),
        bootstrap_seed=int(config["bootstrap"]["seed"]),
    )
    effects, fdr = estimate_hac_effects(
        observations,
        min_inference_n=int(config["inference"]["min_inference_n"]),
        confidence_level=float(config["inference"]["confidence_level"]),
        fdr_alpha=float(config["inference"]["fdr_alpha"]),
        hac_max_lags=int(config["inference"]["hac_max_lags_monthly"]),
    )
    transitions = summarize_transitions(observations, min_pair_n=int(config["transitions"]["min_pair_n"]))
    sensitivity = summarize_roll_sensitivity(observations, thresholds=roll["material_change_thresholds"])
    windows, stability = rolling_stability(
        observations,
        regimes,
        window_months=int(config["time_stability"]["window_months"]),
        step_months=int(config["time_stability"]["step_months"]),
        min_regime_observations=int(config["time_stability"]["min_regime_observations"]),
    )

    destination = output_dir or (ROOT / config["outputs"]["directory"])
    report_destination = report_path or (ROOT / config["outputs"]["report"])
    destination.mkdir(parents=True, exist_ok=True)
    report_destination.parent.mkdir(parents=True, exist_ok=True)
    frames = {
        "regime_forward_return_observations.csv": observations,
        "regime_distribution_summary.csv": summary,
        "regime_hac_effects.csv": effects,
        "regime_fdr_summary.csv": fdr,
        "regime_transition_summary.csv": transitions,
        "regime_roll_sensitivity.csv": sensitivity,
        "regime_rolling_stability.csv": windows,
        "regime_stability_summary.csv": stability,
    }
    for filename, frame in frames.items():
        _write_csv(frame, destination / filename)

    report_destination.write_text(
        _render_report(
            source=source,
            config=config,
            summary=summary,
            effects=effects,
            transitions=transitions,
            sensitivity=sensitivity,
            stability_summary=stability,
        ),
        encoding="utf-8",
    )
    low_sample = effects.loc[effects["sample_status"].eq("LOW_SAMPLE"), ["regime", "horizon_days", "n_regime"]]
    material_roll = sensitivity.loc[sensitivity["material_change"], ["sample", "regime", "horizon_days"]]
    unstable = stability.loc[stability["stability_status"].ne("STABLE_DIRECTION"), ["regime", "horizon_days", "valid_windows"]] if not stability.empty else stability
    output_names = list(frames) + ["part1_handoff.json", "part1_manifest.json"]
    handoff = {
        "part": 1,
        "research_status": source.research_status,
        "research_framework_status": "COMPLETE_FOR_PARTS_1_TO_5",
        "price_source": source.price_source,
        "price_source_role": source.price_source_role,
        "price_column": source.price_column,
        "research_price_source": source.price_source,
        "research_price_source_type": "CONTINUOUS_AUXILIARY" if not source.authoritative else "AUTHORITATIVE_CONTINUOUS",
        "valid_for_research_relationships": True,
        "valid_for_exact_futures_pnl": False,
        "individual_contract_validation_deferred_to_part6": True,
        "authoritative": source.authoritative,
        "sample_start": str(config["research_sample"]["start"]),
        "sample_end": effective_end.isoformat(),
        "horizons": config["returns"]["horizons_trading_days"],
        "regime_counts": {key: int(value) for key, value in regimes["regime"].value_counts().to_dict().items()},
        "major_descriptive_findings": _research_findings(summary, config["returns"]["primary_tactical_horizons"]),
        "statistical_findings": {
            "test_family": "four_regimes_x_five_horizons",
            "reliable_fdr_significant_count": int(effects["fdr_significant"].sum()),
            "total_tests": len(effects),
            "interpretation": "historical conditional association; not causal",
        },
        "low_sample_warnings": low_sample.to_dict("records"),
        "roll_sensitivity_warnings": material_roll.to_dict("records"),
        "stability_warnings": unstable.to_dict("records") if not unstable.empty else [],
        "macro_state_availability": {
            "status": config["continuous_macro_state"]["status"],
            "reason": config["continuous_macro_state"]["reason"],
        },
        "outputs": output_names,
        "limitations": [
            "Yahoo NQ=F is valid for historical relationship research but has uncertain roll treatment.",
            "The continuous source is not valid for exact futures execution/P&L claims.",
            "Frozen regime labels are not walk-forward trading validation.",
            "Path-risk metrics use EOD closes and are not intraday excursions.",
            "No causal or trading conclusion is supported.",
        ],
        "ready_for_part2": True,
        "requires_authoritative_rerun": False,
        "directional_recommendation_generated": False,
        "trading_strategy_generated": False,
    }
    handoff_path = destination / "part1_handoff.json"
    _write_json(handoff, handoff_path)

    config_file = config_path.resolve()
    regime_file = (ROOT / config["research_sample"]["regime_source"]).resolve()
    return_file = (ROOT / roll["return_suspects"]).resolve()
    volume_file = (ROOT / roll["volume_suspects"]).resolve()
    generated_paths = [destination / name for name in frames] + [handoff_path, report_destination]
    timestamp = run_timestamp or datetime.now(timezone.utc).isoformat(timespec="seconds")
    manifest = {
        "part": 1,
        "branch": _git_value("branch", "--show-current"),
        "git_commit": _git_value("rev-parse", "HEAD"),
        "macro_baseline_id": config["macro_baseline_id"],
        "research_start": str(config["research_sample"]["start"]),
        "research_end": effective_end.isoformat(),
        "price_source": source.price_source,
        "price_source_role": source.price_source_role,
        "price_column": source.price_column,
        "research_price_source": source.price_source,
        "research_price_source_type": "CONTINUOUS_AUXILIARY" if not source.authoritative else "AUTHORITATIVE_CONTINUOUS",
        "valid_for_research_relationships": True,
        "valid_for_exact_futures_pnl": False,
        "individual_contract_validation_deferred_to_part6": True,
        "authoritative": source.authoritative,
        "research_status": source.research_status,
        "research_framework_status": "COMPLETE_FOR_PARTS_1_TO_5",
        "regime_source": str(regime_file.relative_to(ROOT)),
        "horizons": config["returns"]["horizons_trading_days"],
        "config_hash": file_sha256(config_file),
        "input_hashes": {str(path.relative_to(ROOT)): file_sha256(path) for path in (source.path, regime_file, return_file, volume_file)},
        "output_hashes": {str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name: file_sha256(path) for path in generated_paths},
        "run_timestamp": timestamp,
        "runtime_versions": {
            "python": platform.python_version(),
            "numpy": importlib.metadata.version("numpy"),
            "pandas": importlib.metadata.version("pandas"),
            "statsmodels": importlib.metadata.version("statsmodels"),
            "pyyaml": importlib.metadata.version("PyYAML"),
        },
        "scope": "descriptive Part 1 research only; no signal, strategy, recommendation, or causal claim",
    }
    _write_json(manifest, destination / "part1_manifest.json")
    return {
        "output_dir": destination,
        "report_path": report_destination,
        "observations": observations,
        "summary": summary,
        "effects": effects,
        "fdr": fdr,
        "transitions": transitions,
        "sensitivity": sensitivity,
        "rolling": windows,
        "stability": stability,
        "handoff": handoff,
        "manifest": manifest,
    }
