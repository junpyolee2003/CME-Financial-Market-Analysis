"""Historical GC analysis. No collection, fitting of regimes, or file writes here."""

from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm

from src.analysis.conditional_returns import (
    _distribution_metrics,
    compute_forward_observations,
)

CELLS = ("RY_up_DXY_up", "RY_up_DXY_down", "RY_down_DXY_up", "RY_down_DXY_down")
FILTERS = ("all", "exclude_return_suspects", "exclude_return_or_volume_suspects")


def normalize_series(frame: pd.DataFrame, column: str, name: str) -> pd.Series:
    """Reject ambiguous dates; preserve missing observations, including holidays."""
    dates = pd.to_datetime(frame["date"], errors="raise")
    if dates.isna().any() or dates.duplicated().any():
        raise ValueError(f"{name}: missing or duplicate dates")
    values = pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype=float)
    values[~np.isfinite(values)] = np.nan
    return pd.Series(values, index=pd.DatetimeIndex(dates), name=name).sort_index()


def prepare_panel(gold: pd.DataFrame, real: pd.DataFrame, dollar: pd.DataFrame) -> pd.DataFrame:
    """Keep the GC calendar BEFORE joining factors: missing FRED days do not shorten h."""
    gc = normalize_series(gold, "Close", "gold")
    ry = normalize_series(real, "value", "real_yield")
    dx = normalize_series(dollar, "Close", "dollar")
    panel = pd.concat([gc, ry.reindex(gc.index), dx.reindex(gc.index)], axis=1)
    panel["gold_position"] = np.arange(len(panel))
    return panel


def price_return(end: pd.Series, start: pd.Series) -> pd.Series:
    return (end / start - 1).where((end > 0) & (start > 0))


def window_flags(index: pd.DatetimeIndex, flags: set[pd.Timestamp], horizon: int, *, forward: bool) -> np.ndarray:
    """Inclusive calendar-date interval, also retaining flags on missing-price dates."""
    ordered = pd.DatetimeIndex(sorted(flags))
    positions = np.arange(len(index))
    starts = positions if forward else np.maximum(positions - horizon, 0)
    ends = np.minimum(positions + horizon, len(index) - 1) if forward else positions
    return (ordered.searchsorted(index[ends], side="right")
            > ordered.searchsorted(index[starts], side="left"))


def factor_observations(panel: pd.DataFrame, horizons: list[int], start: str, end: str,
                        return_flags: set[pd.Timestamp], volume_flags: set[pd.Timestamp],
                        lag: int = 1) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Regression uses [t-h,t]; 2x2 uses factors [t-lag-h,t-lag], GC [t,t+h]."""
    if lag < 1:
        raise ValueError("Conditional factors require at least one completed GC-session lag")
    regressions, conditions = [], []
    dates = pd.Series(panel.index, index=panel.index)
    anchors = (panel.index >= pd.Timestamp(start)) & (panel.index <= pd.Timestamp(end))
    for h in horizons:
        if h <= 0:
            raise ValueError("Horizons must be positive")
        shared = pd.DataFrame({"signal_date": dates, "gold_position": panel.gold_position,
                               "horizon_days": h})
        reg = shared.copy()
        reg["entry_date"], reg["exit_date"] = dates.shift(h), dates
        reg["gold_return"] = price_return(panel.gold, panel.gold.shift(h))
        reg["real_yield_change_pp"] = panel.real_yield - panel.real_yield.shift(h)
        reg["dxy_return"] = price_return(panel.dollar, panel.dollar.shift(h))
        reg["valid"] = reg[["gold_return", "real_yield_change_pp", "dxy_return"]].notna().all(axis=1)
        reg["timing"] = "contemporaneous_explanation"
        cond = shared.copy()
        cond["entry_date"], cond["exit_date"] = dates, dates.shift(-h)
        cond["factor_start_date"], cond["factor_end_date"] = dates.shift(lag + h), dates.shift(lag)
        cond["forward_return"] = price_return(panel.gold.shift(-h), panel.gold)
        cond["real_yield_change_pp"] = panel.real_yield.shift(lag) - panel.real_yield.shift(lag + h)
        cond["dxy_return"] = price_return(panel.dollar.shift(lag), panel.dollar.shift(lag + h))
        cond["valid"] = cond[["forward_return", "real_yield_change_pp", "dxy_return"]].notna().all(axis=1)
        cond["condition"] = "missing"
        ry, dx = cond.real_yield_change_pp, cond.dxy_return
        cond.loc[cond.valid & ((ry == 0) | (dx == 0)), "condition"] = "zero_change"
        for ry_up in (True, False):
            for dx_up in (True, False):
                match = (ry > 0 if ry_up else ry < 0) & (dx > 0 if dx_up else dx < 0)
                label = f"RY_{'up' if ry_up else 'down'}_DXY_{'up' if dx_up else 'down'}"
                cond.loc[cond.valid & match, "condition"] = label
        cond["timing"] = "lagged_condition_forward_outcome"
        for frame, forward in ((reg, False), (cond, True)):
            frame["return_roll_suspect"] = window_flags(panel.index, return_flags, h, forward=forward)
            frame["volume_roll_suspect"] = window_flags(panel.index, volume_flags, h, forward=forward)
        regressions.append(reg.loc[anchors].reset_index(drop=True))
        conditions.append(cond.loc[anchors].reset_index(drop=True))
    return pd.concat(regressions, ignore_index=True), pd.concat(conditions, ignore_index=True)


def sample_mask(frame: pd.DataFrame, sample: str) -> pd.Series:
    if sample == "all":
        return pd.Series(True, index=frame.index)
    if sample == "exclude_return_suspects":
        return ~frame.return_roll_suspect
    if sample == "exclude_return_or_volume_suspects":
        return ~(frame.return_roll_suspect | frame.volume_roll_suspect)
    raise ValueError(f"Unknown sample: {sample}")


def period_metadata(frame: pd.DataFrame) -> dict:
    result = {}
    for column, prefix in (("signal_date", "anchor"), ("entry_date", "return_start"), ("exit_date", "return_end")):
        result[prefix + "_min"] = frame[column].min()
        result[prefix + "_max"] = frame[column].max()
    return result


def regime_observations(regimes: pd.DataFrame, prices: pd.DataFrame, horizons: list[int],
                        return_flags: set[pd.Timestamp], volume_flags: set[pd.Timestamp]) -> pd.DataFrame:
    """Reuse the frozen engine, requiring exact signal-day closes (never older entry)."""
    output = compute_forward_observations(
        regimes, prices, asset="GC", ticker="GC=F", horizons=horizons,
        return_suspect_dates=return_flags, volume_suspect_dates=volume_flags,
        maximum_entry_lag_days=0,
    )
    # The shared function drops invalid closes. Verify that it did not shorten h.
    calendar = pd.DatetimeIndex(pd.to_datetime(prices.date))
    positions = calendar.get_indexer(output.entry_date) + output.horizon_days.to_numpy()
    if (positions >= len(calendar)).any() or not np.array_equal(calendar[positions], output.exit_date.to_numpy()):
        raise ValueError("Shared return engine shortened a window across missing GC closes")
    return output


def distribution_summary(observations: pd.DataFrame, group: str, labels: list[str],
                         warning_below: int, *, conditional: bool = False) -> pd.DataFrame:
    """Same tail/quantile definitions as existing analysis; preserve empty groups."""
    rows = []
    for h, raw in observations.groupby("horizon_days", sort=True):
        for sample in FILTERS:
            selected = raw.loc[sample_mask(raw, sample)]
            if conditional:
                selected = selected.loc[selected.valid & selected.condition.isin(CELLS)]
            baseline = _distribution_metrics(selected.forward_return, len(selected))
            for label in ["All", *labels]:
                part = selected if label == "All" else selected.loc[selected[group] == label]
                metrics = _distribution_metrics(part.forward_return, len(part))
                valid = part.loc[part.forward_return.notna()]
                rows.append({"horizon_days": h, "sample": sample, group: label,
                             **metrics, **period_metadata(valid),
                             "mean_minus_unconditional": metrics["mean"] - baseline["mean"],
                             "median_minus_unconditional": metrics["median"] - baseline["median"],
                             "positive_rate_minus_unconditional": metrics["positive_rate"] - baseline["positive_rate"],
                             "low_sample_warning": metrics["n_valid"] < warning_below,
                             "overlapping_windows": conditional,
                             "comparison_population": "four_nonzero_cells" if conditional else "frozen_month_end_signals",
                             "interpretation": "historical_conditioning_not_prediction"})
    return pd.DataFrame(rows)


def fit_regression(frame: pd.DataFrame, lags: int) -> tuple[np.ndarray, np.ndarray, float]:
    """OLS with Bartlett HAC on ORIGINAL GC sessions, not compressed complete cases."""
    x = np.column_stack([np.ones(len(frame)), frame.real_yield_change_pp, frame.dxy_return])
    if len(frame) <= x.shape[1] or np.linalg.matrix_rank(x) < x.shape[1]:
        raise ValueError("Insufficient observations or rank-deficient regression")
    fit = sm.OLS(frame.gold_return.to_numpy(), x).fit()
    pos = frame.gold_position.to_numpy(dtype=int)
    scores = np.zeros((pos.max() - pos.min() + 1, x.shape[1]))
    scores[pos - pos.min()] = x * fit.resid[:, None]
    meat = scores.T @ scores
    for lag in range(1, min(lags, len(scores) - 1) + 1):
        cross = scores[lag:].T @ scores[:-lag]
        meat += (1 - lag / (lags + 1)) * (cross + cross.T)
    bread = np.linalg.inv(x.T @ x)
    cov = bread @ meat @ bread * len(frame) / (len(frame) - x.shape[1])
    return fit.params, np.sqrt(np.maximum(np.diag(cov), 0)), float(fit.rsquared)


def regression_summary(observations: pd.DataFrame, warning_below: int) -> pd.DataFrame:
    rows = []
    for h, raw in observations.groupby("horizon_days", sort=True):
        for sample in FILTERS:
            valid = raw.loc[raw.valid & sample_mask(raw, sample)].sort_values("gold_position")
            for sampling in ("all_sessions", "nonoverlapping_fixed_grid"):
                part = valid if sampling == "all_sessions" else valid.loc[valid.gold_position % h == 0]
                status = "ok"
                try:
                    beta, se, r2 = fit_regression(part, int(h))
                except ValueError as exc:
                    beta, se, r2 = np.full(3, np.nan), np.full(3, np.nan), np.nan
                    status = str(exc)
                for i, term in enumerate(("intercept", "real_yield_change_pp", "dxy_return")):
                    is_real = term == "real_yield_change_pp"
                    rows.append({"horizon_days": h, "sample": sample, "sampling": sampling,
                                 "term": term, "coefficient": beta[i], "standard_error_hac": se[i],
                                 "t_stat_hac": beta[i] / se[i] if se[i] > 0 else np.nan,
                                 "r_squared": r2, "n_valid": len(part), "hac_lags_gold_sessions": h,
                                 "effect_10bp_gold_pct_points": beta[i] * 10 if is_real else np.nan,
                                 "se_10bp_gold_pct_points": se[i] * 10 if is_real else np.nan,
                                 "effect_dxy_1pct_gold_pct_points": beta[i] if term == "dxy_return" else np.nan,
                                 **period_metadata(part), "status": status,
                                 "low_sample_warning": len(part) < warning_below,
                                 "interpretation": "same_window_explanation_not_prediction_or_causality"})
    return pd.DataFrame(rows)
