"""Read-only WTI diagnostics; frozen regimes are never refitted or relabelled."""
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


def daily_price_diagnostics(prices: pd.DataFrame) -> pd.DataFrame:
    out = dated_values(prices)
    previous = out["value"].shift(1)
    out["previous_date"] = out["date"].shift(1)
    out["dollar_change"] = out["value"].diff()
    valid = previous.gt(0) & out["value"].gt(0)
    out["daily_return"] = out["value"].div(previous).sub(1).where(valid)
    out["nonpositive_pair"] = previous.le(0) | out["value"].le(0)
    out["volatility_20d_annualized"] = out["daily_return"].rolling(20, min_periods=20).std(ddof=1) * np.sqrt(252)
    for horizon in (3, 5, 10):
        base = out["value"].shift(horizon)
        positive_window = out["value"].gt(0).rolling(horizon + 1, min_periods=horizon + 1).sum().eq(horizon + 1)
        out[f"trailing_return_{horizon}d"] = out["value"].div(base).sub(1).where(positive_window)
    return out


def episode_uncertainty(observations: pd.DataFrame, *, replications: int = 3000,
                        seed: int = 20260929, confidence_level: float = 0.95,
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
        selected = observations.loc[mask]
        summary = summarize_distributions(selected)
        summary.insert(0, "period", name)
        out.append(summary)
    return pd.concat(out, ignore_index=True)


def seasonal_inventory(frame: pd.DataFrame, years: int = 5, minimum_years: int = 5) -> pd.DataFrame:
    """Prior ISO years only, same ISO week. No interpolation of absent week 53."""
    if years < minimum_years or minimum_years < 1:
        raise ValueError("Invalid seasonal comparison window")
    out = dated_values(frame)
    iso = out.date.dt.isocalendar()
    out["iso_year"], out["iso_week"] = iso.year.astype(int), iso.week.astype(int)
    if out.duplicated(["iso_year", "iso_week"]).any():
        raise ValueError("Multiple inventory rows in a single ISO week")
    lookup = out.set_index(["iso_year", "iso_week"])["value"]
    baselines, counts, comparison_years = [], [], []
    for row in out.itertuples(index=False):
        prior = [(y, lookup.get((y, row.iso_week), np.nan)) for y in range(row.iso_year - years, row.iso_year)]
        available = [(y, v) for y, v in prior if pd.notna(v)]
        counts.append(len(available))
        comparison_years.append("|".join(str(y) for y, _ in available))
        baselines.append(float(np.mean([v for _, v in available])) if len(available) >= minimum_years else np.nan)
    out["seasonal_years_available"] = counts
    out["seasonal_comparison_years"] = comparison_years
    out["prior_5y_same_iso_week_mean"] = baselines
    out["deviation_thousand_barrels"] = out.value - out.prior_5y_same_iso_week_mean
    out["deviation_pct"] = out.value.div(out.prior_5y_same_iso_week_mean).sub(1)
    consecutive = out.date.diff().dt.days.eq(7)
    out["weekly_change"] = out.value.diff().where(consecutive)
    return out


def cot_position_context(frame: pd.DataFrame, as_of: str, *, window: int = 52,
                         min_observations: int = 52, contract_code: str = "067651") -> pd.DataFrame:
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
    long = pd.to_numeric(out.M_Money_Positions_Long_All, errors="raise")
    short = pd.to_numeric(out.M_Money_Positions_Short_All, errors="raise")
    interest = pd.to_numeric(out.Open_Interest_All, errors="raise")
    out["managed_money_long"], out["managed_money_short"] = long, short
    out["managed_money_net"] = long - short
    out["open_interest"] = interest
    out["managed_money_net_oi"] = out.managed_money_net.div(interest.where(interest.gt(0)))
    out["weekly_net_change"] = out.managed_money_net.diff().where(out.as_of_date.diff().dt.days.eq(7))
    def midpoint_rank(values):
        latest = values[-1]
        return (np.sum(values < latest) + 0.5 * np.sum(values == latest)) / len(values)
    out["net_oi_trailing_52_report_percentile"] = out.managed_money_net_oi.rolling(
        window, min_periods=min_observations).apply(midpoint_rank, raw=True)
    return out[["as_of_date", "release_date", "release_date_source", "managed_money_long", "managed_money_short",
                "managed_money_net", "open_interest", "managed_money_net_oi", "weekly_net_change",
                "net_oi_trailing_52_report_percentile"]]


def historical_curve(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    curve = None
    for key, frame in frames.items():
        series = dated_values(frame).rename(columns={"value": key})
        curve = series if curve is None else curve.merge(series, on="date", validate="one_to_one", how="inner")
    if curve is None or not {"M1", "M2", "M3", "M4"}.issubset(curve.columns):
        raise ValueError("Four verified futures slots are required")
    for month in (2, 3, 4):
        curve[f"M1_minus_M{month}"] = curve.M1 - curve[f"M{month}"]
    curve["curve_state"] = np.select([curve.M1_minus_M2.gt(0), curve.M1_minus_M2.lt(0)],
                                     ["backwardation", "contango"], default="flat")
    return curve.sort_values("date").reset_index(drop=True)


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
