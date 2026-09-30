"""Read-only silver diagnostics; frozen regimes are never refitted or relabelled.

The generic helpers follow the same definitions as the WTI first pass so that the
two reports stay comparable, but this module depends only on silver inputs.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.analysis.conditional_returns import summarize_distributions


def dated_values(frame: pd.DataFrame, value_column: str = "value") -> pd.DataFrame:
    out = frame[["date", value_column]].copy().rename(columns={value_column: "value"})
    out["date"] = pd.to_datetime(out["date"], errors="raise")
    if out["date"].isna().any() or out["date"].duplicated().any():
        raise ValueError("Missing or duplicate source dates")
    out["value"] = pd.to_numeric(out["value"], errors="coerce")
    if np.isinf(out["value"]).any():
        raise ValueError("Infinite source values")
    return out.sort_values("date").reset_index(drop=True)


def midpoint_percentile(values: np.ndarray) -> float:
    """Rank of the last value inside its window; ties count half."""
    latest = values[-1]
    return (np.sum(values < latest) + 0.5 * np.sum(values == latest)) / len(values)


def daily_price_diagnostics(prices: pd.DataFrame) -> pd.DataFrame:
    out = dated_values(prices)
    previous = out["value"].shift(1)
    out["previous_date"] = out["date"].shift(1)
    out["dollar_change"] = out["value"].diff()
    valid = previous.gt(0) & out["value"].gt(0)
    out["daily_return"] = out["value"].div(previous).sub(1).where(valid)
    out["volatility_20d_annualized"] = out["daily_return"].rolling(20, min_periods=20).std(ddof=1) * np.sqrt(252)
    for horizon in (3, 5, 10, 20):
        base = out["value"].shift(horizon)
        positive_window = out["value"].gt(0).rolling(horizon + 1, min_periods=horizon + 1).sum().eq(horizon + 1)
        out[f"trailing_return_{horizon}d"] = out["value"].div(base).sub(1).where(positive_window)
    out["high_252obs"] = out["value"].rolling(252, min_periods=252).max()
    out["drawdown_from_252obs_high"] = out["value"].div(out["high_252obs"]).sub(1)
    return out


def episode_uncertainty(observations: pd.DataFrame, *, replications: int = 3000,
                        seed: int = 20260930, confidence_level: float = 0.95,
                        minimum_episodes: int = 2) -> pd.DataFrame:
    """Resample whole contiguous regime episodes, not individual months.

    A single episode cannot yield a meaningful across-episode interval. These
    exploratory intervals assume exchangeable episodes and are not p-values.
    """
    if replications < 1 or not 0 < confidence_level < 1 or minimum_episodes < 2:
        raise ValueError("Invalid bootstrap configuration")
    summary = summarize_distributions(observations)
    rng = np.random.default_rng(seed)
    rows = []
    for row in summary.to_dict("records"):
        group = observations.loc[observations.horizon_days.eq(row["horizon_days"])].copy()
        if row["regime"] != "All":
            group = group.loc[group.regime.eq(row["regime"])]
        group = group.dropna(subset=["forward_return"])
        episodes = [g.forward_return.to_numpy() for _, g in group.groupby("run_id", sort=True)]
        row["n_episodes"] = len(episodes)
        row["first_signal"] = group.signal_date.min()
        row["last_signal"] = group.signal_date.max()
        row["median_ci_low"] = row["median_ci_high"] = np.nan
        row["positive_rate_ci_low"] = row["positive_rate_ci_high"] = np.nan
        row["ci_status"] = "insufficient_episodes"
        if len(episodes) >= minimum_episodes:
            medians, rates = np.empty(replications), np.empty(replications)
            for i in range(replications):
                chosen = rng.integers(0, len(episodes), size=len(episodes))
                values = np.concatenate([episodes[j] for j in chosen])
                medians[i], rates[i] = np.median(values), np.mean(values > 0)
            alpha = (1 - confidence_level) / 2
            row["median_ci_low"], row["median_ci_high"] = np.quantile(medians, [alpha, 1 - alpha])
            row["positive_rate_ci_low"], row["positive_rate_ci_high"] = np.quantile(rates, [alpha, 1 - alpha])
            row["ci_status"] = "exploratory_episode_bootstrap"
        rows.append(row)
    return pd.DataFrame(rows)


def temporal_sensitivity(observations: pd.DataFrame, split: str = "2018-01-01") -> pd.DataFrame:
    out = []
    for name, mask in [("before_2018", observations.signal_date.lt(split)),
                       ("2018_onward", observations.signal_date.ge(split))]:
        summary = summarize_distributions(observations.loc[mask])
        summary.insert(0, "period", name)
        out.append(summary)
    return pd.concat(out, ignore_index=True)


def cot_position_context(frame: pd.DataFrame, as_of: str, *, window: int = 52,
                         min_observations: int = 52, contract_code: str = "084691") -> pd.DataFrame:
    """Only reports with a known release date by as_of; descriptive positions."""
    out = frame.copy()
    codes = out["CFTC_Contract_Market_Code"].astype("string").str.strip().str.zfill(6)
    if not codes.eq(contract_code).all():
        raise ValueError("Unexpected CFTC contract code")
    out["as_of_date"] = pd.to_datetime(out.as_of_date, errors="raise")
    out["release_date"] = pd.to_datetime(out.release_date, errors="raise")
    if out.as_of_date.duplicated().any():
        raise ValueError("Duplicate COT reference dates")
    eligible = (out.as_of_date.le(pd.Timestamp(as_of)) & out.release_date.le(pd.Timestamp(as_of))
                & out.release_date.notna() & out.release_date_source.ne("unknown_shutdown"))
    out = out.loc[eligible].sort_values("as_of_date").reset_index(drop=True)

    def number(column):
        return pd.to_numeric(out[column], errors="raise")

    interest = number("Open_Interest_All")
    out["open_interest"] = interest
    out["managed_money_long"], out["managed_money_short"] = number("M_Money_Positions_Long_All"), number("M_Money_Positions_Short_All")
    out["managed_money_net"] = out.managed_money_long - out.managed_money_short
    out["producer_net"] = number("Prod_Merc_Positions_Long_All") - number("Prod_Merc_Positions_Short_All")
    out["swap_net"] = number("Swap_Positions_Long_All") - number("Swap__Positions_Short_All")
    out["managed_money_net_oi"] = out.managed_money_net.div(interest.where(interest.gt(0)))
    weekly = out.as_of_date.diff().dt.days.eq(7)
    out["weekly_net_change"] = out.managed_money_net.diff().where(weekly)
    out["weekly_open_interest_change"] = interest.diff().where(weekly)
    out["net_oi_trailing_52_report_percentile"] = out.managed_money_net_oi.rolling(
        window, min_periods=min_observations).apply(midpoint_percentile, raw=True)
    out["net_oi_trailing_260_report_percentile"] = out.managed_money_net_oi.rolling(
        260, min_periods=260).apply(midpoint_percentile, raw=True)
    return out[["as_of_date", "release_date", "release_date_source", "open_interest", "weekly_open_interest_change",
                "managed_money_long", "managed_money_short", "managed_money_net", "managed_money_net_oi",
                "weekly_net_change", "net_oi_trailing_52_report_percentile", "net_oi_trailing_260_report_percentile",
                "producer_net", "swap_net"]]


def macro_change_correlations(daily: pd.DataFrame, macros: dict[str, pd.DataFrame],
                              transforms: dict[str, str], *, start: str, training_end: str) -> pd.DataFrame:
    """Associate changes with identical start/end dates; never forward-fill."""
    rows = []
    for name, frame in macros.items():
        macro = dated_values(frame)
        macro["macro_previous_date"] = macro.date.shift(1)
        if transforms[name] == "percentage_return":
            previous = macro.value.shift(1)
            macro["change"] = macro.value.div(previous).sub(1).where(previous.gt(0) & macro.value.gt(0))
        elif transforms[name] == "first_difference_pp":
            macro["change"] = macro.value.diff()
        else:
            raise ValueError("Unknown macro transform")
        joined = daily.merge(macro[["date", "macro_previous_date", "change"]], on="date", how="inner", validate="one_to_one")
        joined = joined.loc[joined.previous_date.eq(joined.macro_previous_date)].dropna(subset=["daily_return", "change"])
        for period, mask in [("2009_2025", joined.date.between(start, training_end)),
                             ("2026_to_snapshot", joined.date.gt(training_end))]:
            group = joined.loc[mask]
            for sample, filtered in [("all_positive_pairs", group),
                                     ("exclude_return_suspects", group.loc[~group.return_roll_suspect])]:
                rows.append({"series": name, "period": period, "sample": sample, "transform": transforms[name],
                             "n_pairs": len(filtered), "first_date": filtered.date.min(), "last_date": filtered.date.max(),
                             "pearson": filtered.daily_return.corr(filtered.change) if len(filtered) >= 3 else np.nan,
                             "spearman": filtered.daily_return.corr(filtered.change, method="spearman") if len(filtered) >= 3 else np.nan})
    return pd.DataFrame(rows)


def contract_trace(continuous: pd.DataFrame, contracts: dict[str, pd.DataFrame], *, tolerance: float = 1e-6) -> pd.DataFrame:
    """Name the dated silver contract whose close equals the continuous close on each date.

    An empty match means the continuous series cannot be tied to any pinned contract that day.
    Repeated identical volume on consecutive days is flagged as a likely vendor artifact.
    """
    base = continuous[["date", "Close", "Volume"]].copy()
    base["date"] = pd.to_datetime(base.date)
    matches = []
    for row in base.itertuples(index=False):
        hit = []
        for name, frame in contracts.items():
            same = frame.loc[pd.to_datetime(frame.date).eq(row.date), "Close"]
            if len(same) and abs(float(same.iloc[0]) - float(row.Close)) <= tolerance * max(1.0, abs(float(row.Close))):
                hit.append(name)
        matches.append("|".join(hit))
    base["matched_contract"] = matches
    base["volume_repeats_previous"] = base.Volume.eq(base.Volume.shift(1)) & base.Volume.gt(0)
    return base
