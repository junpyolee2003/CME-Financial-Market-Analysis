"""Regime-conditioned forward return distributions and roll sensitivity."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import numpy as np
import pandas as pd


EXPECTED_LABEL_COUNTS = {
    "Reflation_Recovery": 71,
    "High_Inflation_Slowdown": 44,
    "Disinflationary_Slowdown": 67,
    "Overheating_Late_Expansion": 12,
}


def expand_regime_runs(runs: pd.DataFrame, calendar_dates: pd.Series) -> pd.DataFrame:
    """Expand frozen regime episodes to Nasdaq-futures month-end dates."""

    required = {"run_id", "cluster", "regime", "start_date", "end_date", "months"}
    missing = required.difference(runs.columns)
    if missing:
        raise KeyError(f"Missing regime-run columns: {sorted(missing)}")

    calendar = pd.DataFrame({"date": pd.to_datetime(calendar_dates, errors="coerce")})
    calendar = calendar.dropna().drop_duplicates().sort_values("date")
    calendar["period"] = calendar["date"].dt.to_period("M")
    month_ends = calendar.groupby("period", as_index=False)["date"].max()

    expanded: list[pd.DataFrame] = []
    for run in runs.sort_values("run_id").itertuples(index=False):
        start = pd.Timestamp(run.start_date)
        end = pd.Timestamp(run.end_date)
        start_period = start.to_period("M")
        end_period = end.to_period("M")
        selected = month_ends.loc[
            month_ends["period"].between(start_period, end_period)
        ].copy()
        if len(selected) != int(run.months):
            raise ValueError(
                f"Run {run.run_id} expected {run.months} months, found {len(selected)}."
            )
        if selected.iloc[0]["date"] != start or selected.iloc[-1]["date"] != end:
            raise ValueError(
                f"Run {run.run_id} boundaries do not match the NQ month-end calendar."
            )
        selected["run_id"] = int(run.run_id)
        selected["cluster"] = int(run.cluster)
        selected["regime"] = str(run.regime)
        expanded.append(selected)

    result = pd.concat(expanded, ignore_index=True)
    result = result[["date", "run_id", "cluster", "regime"]].sort_values("date")
    if result["date"].duplicated().any():
        raise ValueError("Expanded regime dates are not unique.")
    if len(result) != 194:
        raise ValueError(f"Expected 194 monthly regimes, found {len(result)}.")
    counts = result["regime"].value_counts().to_dict()
    if counts != EXPECTED_LABEL_COUNTS:
        raise ValueError(f"Unexpected regime counts: {counts}")
    return result.reset_index(drop=True)


def prepare_prices(frame: pd.DataFrame) -> pd.DataFrame:
    required = {"date", "Close"}
    missing = required.difference(frame.columns)
    if missing:
        raise KeyError(f"Missing price columns: {sorted(missing)}")
    result = frame.copy()
    result["date"] = pd.to_datetime(result["date"], errors="coerce")
    result["Close"] = pd.to_numeric(result["Close"], errors="coerce")
    result = result.dropna(subset=["date", "Close"]).sort_values("date")
    result = result.drop_duplicates("date", keep="last").reset_index(drop=True)
    return result


def compute_forward_observations(
    regimes: pd.DataFrame,
    prices: pd.DataFrame,
    *,
    asset: str,
    ticker: str,
    horizons: Iterable[int] = (3, 5, 10),
    return_suspect_dates: set[pd.Timestamp] | None = None,
    volume_suspect_dates: set[pd.Timestamp] | None = None,
    maximum_entry_lag_days: int = 3,
) -> pd.DataFrame:
    """Compute close-to-close forward returns at monthly signal dates."""

    price = prepare_prices(prices)
    price_dates = pd.DatetimeIndex(price["date"])
    return_suspects = return_suspect_dates or set()
    volume_suspects = volume_suspect_dates or set()
    rows: list[dict[str, Any]] = []

    for signal in regimes.itertuples(index=False):
        signal_date = pd.Timestamp(signal.date)
        entry_position = int(price_dates.searchsorted(signal_date, side="right") - 1)
        if entry_position < 0:
            continue
        entry_date = price_dates[entry_position]
        entry_lag = int((signal_date - entry_date).days)
        if entry_lag > maximum_entry_lag_days:
            continue

        for horizon in horizons:
            if int(horizon) <= 0:
                raise ValueError("Forward-return horizons must be positive.")
            exit_position = entry_position + int(horizon)
            if exit_position >= len(price):
                continue
            exit_date = price_dates[exit_position]
            entry_close = float(price.iloc[entry_position]["Close"])
            exit_close = float(price.iloc[exit_position]["Close"])
            window_dates = set(price_dates[entry_position : exit_position + 1])
            nonpositive = entry_close <= 0 or exit_close <= 0
            forward_return = (
                np.nan if nonpositive else (exit_close / entry_close) - 1.0
            )
            rows.append(
                {
                    "signal_date": signal_date,
                    "run_id": int(signal.run_id),
                    "cluster": int(signal.cluster),
                    "regime": str(signal.regime),
                    "asset": asset,
                    "ticker": ticker,
                    "horizon_days": int(horizon),
                    "entry_date": entry_date,
                    "entry_lag_days": entry_lag,
                    "exit_date": exit_date,
                    "entry_close": entry_close,
                    "exit_close": exit_close,
                    "forward_return": forward_return,
                    "nonpositive_price": nonpositive,
                    "return_roll_suspect": bool(window_dates & return_suspects),
                    "volume_roll_suspect": bool(window_dates & volume_suspects),
                }
            )

    return pd.DataFrame(rows).sort_values(
        ["asset", "signal_date", "horizon_days"]
    ).reset_index(drop=True)


def _distribution_metrics(values: pd.Series, n_total: int) -> dict[str, float | int]:
    sample = pd.to_numeric(values, errors="coerce").dropna()
    if sample.empty:
        return {
            "n_total": int(n_total),
            "n_valid": 0,
            "mean": np.nan,
            "median": np.nan,
            "standard_deviation": np.nan,
            "p10": np.nan,
            "p25": np.nan,
            "p75": np.nan,
            "p90": np.nan,
            "positive_rate": np.nan,
            "expected_shortfall_10": np.nan,
            "skew": np.nan,
            "upside_tail": np.nan,
            "downside_tail": np.nan,
            "tail_asymmetry": np.nan,
        }

    p10, p25, median, p75, p90 = sample.quantile([0.10, 0.25, 0.50, 0.75, 0.90])
    upside = p90 - median
    downside = median - p10
    return {
        "n_total": int(n_total),
        "n_valid": int(len(sample)),
        "mean": float(sample.mean()),
        "median": float(median),
        "standard_deviation": float(sample.std(ddof=1)),
        "p10": float(p10),
        "p25": float(p25),
        "p75": float(p75),
        "p90": float(p90),
        "positive_rate": float((sample > 0).mean()),
        "expected_shortfall_10": float(sample.loc[sample <= p10].mean()),
        "skew": float(sample.skew()),
        "upside_tail": float(upside),
        "downside_tail": float(downside),
        "tail_asymmetry": float(upside - downside),
    }


def summarize_distributions(observations: pd.DataFrame) -> pd.DataFrame:
    """Summarize each regime and append an unconditional comparison."""

    rows: list[dict[str, Any]] = []
    keys = ["asset", "ticker", "horizon_days"]
    for key, base in observations.groupby(keys, sort=True):
        unconditional = _distribution_metrics(base["forward_return"], len(base))
        rows.append(
            {
                "asset": key[0],
                "ticker": key[1],
                "horizon_days": key[2],
                "regime": "All",
                **unconditional,
                "median_minus_unconditional": 0.0,
                "positive_rate_minus_unconditional": 0.0,
            }
        )
        for regime, group in base.groupby("regime", sort=True):
            metrics = _distribution_metrics(group["forward_return"], len(group))
            rows.append(
                {
                    "asset": key[0],
                    "ticker": key[1],
                    "horizon_days": key[2],
                    "regime": regime,
                    **metrics,
                    "median_minus_unconditional": (
                        metrics["median"] - unconditional["median"]
                    ),
                    "positive_rate_minus_unconditional": (
                        metrics["positive_rate"] - unconditional["positive_rate"]
                    ),
                }
            )
    return pd.DataFrame(rows).sort_values(
        ["asset", "horizon_days", "regime"]
    ).reset_index(drop=True)


def summarize_roll_sensitivity(observations: pd.DataFrame) -> pd.DataFrame:
    """Compare full samples with two increasingly strict roll filters."""

    samples = {
        "all": pd.Series(True, index=observations.index),
        "exclude_return_suspects": ~observations["return_roll_suspect"],
        "exclude_return_or_volume_suspects": ~(
            observations["return_roll_suspect"]
            | observations["volume_roll_suspect"]
        ),
    }
    outputs: list[pd.DataFrame] = []
    for sample_name, mask in samples.items():
        summary = summarize_distributions(observations.loc[mask].copy())
        summary.insert(0, "sample", sample_name)
        outputs.append(summary)
    combined = pd.concat(outputs, ignore_index=True)

    all_metrics = combined.loc[
        combined["sample"] == "all",
        ["asset", "horizon_days", "regime", "median", "positive_rate"],
    ].rename(
        columns={
            "median": "all_sample_median",
            "positive_rate": "all_sample_positive_rate",
        }
    )
    combined = combined.merge(
        all_metrics,
        on=["asset", "horizon_days", "regime"],
        how="left",
        validate="many_to_one",
    )
    combined["median_change_vs_all"] = (
        combined["median"] - combined["all_sample_median"]
    )
    combined["positive_rate_change_vs_all"] = (
        combined["positive_rate"] - combined["all_sample_positive_rate"]
    )
    return combined.sort_values(
        ["asset", "horizon_days", "regime", "sample"]
    ).reset_index(drop=True)
