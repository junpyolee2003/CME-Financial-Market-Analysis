"""Statistics for the silver integrated research (Part 1 macro, Part 2 positioning/seasonality,
Part 3 market structure). Silver-only targets; explanatory variables never use silver prices
from the future.

Conventions
- Forward return at row t over h sessions: Close[t+h] / Close[t] - 1 (no entry-day return).
- Historical selection sample: 2009-11-01..2025-12-31, and the forward path must also end by
  2025-12-31. 2026 rows are out-of-sample context only.
- Spearman rho uses every eligible row; its p-value uses a non-overlapping subsample (every
  h-th row) so overlapping forward windows do not inflate significance.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np
import pandas as pd
from scipy import stats

HISTORICAL_START = pd.Timestamp("2009-11-01")
HISTORICAL_END = pd.Timestamp("2025-12-31")
HORIZONS = (5, 10, 20)


# ---------------------------------------------------------------- targets
def target_panel(prices: pd.DataFrame, return_suspects: Iterable = (), volume_suspects: Iterable = ()) -> pd.DataFrame:
    p = prices[["date", "Open", "High", "Low", "Close", "Volume"]].copy()
    p["date"] = pd.to_datetime(p["date"])
    p = p.dropna(subset=["Close"]).sort_values("date").drop_duplicates("date").reset_index(drop=True)
    close = p["Close"].where(p["Close"] > 0)
    log_ret = np.log(close).diff()
    for h in (5, 20, 60):
        p[f"ret_{h}d"] = close / close.shift(h) - 1
    p["HV20"] = log_ret.rolling(20, min_periods=20).std(ddof=1) * np.sqrt(252)
    p["HV5_HV20"] = (log_ret.rolling(5, min_periods=5).std(ddof=1) * np.sqrt(252)) / p["HV20"]
    rs = {pd.Timestamp(d).normalize() for d in return_suspects}
    vs = {pd.Timestamp(d).normalize() for d in volume_suspects}
    p["return_suspect"] = p["date"].isin(rs)
    p["volume_suspect"] = p["date"].isin(vs)
    for h in HORIZONS:
        exit_close = close.shift(-h)
        p[f"fwd_{h}d"] = exit_close / close - 1
        p[f"exit_date_{h}d"] = p["date"].shift(-h)
        # suspect anywhere in (t, t+h]
        p[f"roll_suspect_{h}d"] = (
            (p["return_suspect"] | p["volume_suspect"]).astype(int)[::-1].rolling(h, min_periods=1).max()[::-1]
            .shift(-1).fillna(0).astype(bool))
    p["historical"] = p["date"].between(HISTORICAL_START, HISTORICAL_END)
    return p


def historical_rows(panel: pd.DataFrame, horizon: int) -> pd.Series:
    """Rows whose signal date and forward exit both lie inside the historical sample."""
    return panel["historical"] & panel[f"exit_date_{horizon}d"].le(HISTORICAL_END) & panel[f"fwd_{horizon}d"].notna()


# ---------------------------------------------------------------- macro alignment
def lag_daily(series: pd.DataFrame, name: str, sessions: int = 1) -> pd.DataFrame:
    s = series[["date", "value"]].copy()
    s["date"] = pd.to_datetime(s["date"])
    s = s.dropna().sort_values("date").drop_duplicates("date")
    s["value"] = s["value"].shift(sessions)  # value known after the previous session
    return s.rename(columns={"value": name})


def monthly_available(frame: pd.DataFrame, value_cols: list[str], lag_months: int = 1) -> pd.DataFrame:
    """Month-stamped values become usable at the start of the month after the publication lag.

    A value for month M (any date inside M) is usable from the first day of month M+1+lag.
    """
    f = frame.copy()
    f["period"] = pd.to_datetime(f["date"]).dt.to_period("M")
    f = f.sort_values("period").drop_duplicates("period", keep="last")
    f["available_from"] = (f["period"] + 1 + lag_months).dt.to_timestamp()
    return f[["available_from", "period", *value_cols]]


def attach_asof(panel: pd.DataFrame, other: pd.DataFrame, on: str) -> pd.DataFrame:
    right = other.sort_values(on).rename(columns={on: "_k"})
    merged = pd.merge_asof(panel.sort_values("date"), right, left_on="date", right_on="_k", direction="backward")
    return merged.drop(columns="_k")


# ---------------------------------------------------------------- statistics
def bh_fdr(p_values: pd.Series) -> pd.Series:
    p = pd.Series(p_values, dtype=float)
    valid = p.dropna()
    if valid.empty:
        return p * np.nan
    order = valid.sort_values()
    m = len(order)
    ranked = order * m / np.arange(1, m + 1)
    q = np.minimum.accumulate(ranked[::-1])[::-1].clip(upper=1.0)
    out = pd.Series(np.nan, index=p.index)
    out.loc[q.index] = q.values
    return out


def spearman_nonoverlap(x: pd.Series, y: pd.Series, horizon: int) -> dict:
    data = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(data) < 30:
        return {"n": len(data), "rho": np.nan, "pearson": np.nan, "n_nonoverlap": 0, "p": np.nan}
    rho = stats.spearmanr(data.x, data.y).statistic
    pearson = data.x.corr(data.y)
    thin = data.iloc[::horizon]
    p = stats.spearmanr(thin.x, thin.y).pvalue if len(thin) >= 20 else np.nan
    return {"n": len(data), "rho": rho, "pearson": pearson, "n_nonoverlap": len(thin), "p": p}


def newey_west_ols(y: np.ndarray, x: np.ndarray, lags: int) -> dict:
    """OLS of y on [1, x] with Bartlett-kernel Newey-West standard errors."""
    mask = np.isfinite(y) & np.isfinite(x)
    y, x = y[mask], x[mask]
    n = len(y)
    if n < 30:
        return {"n": n, "beta": np.nan, "se": np.nan, "t": np.nan, "p": np.nan}
    X = np.column_stack([np.ones(n), x])
    xtx_inv = np.linalg.inv(X.T @ X)
    beta = xtx_inv @ X.T @ y
    u = y - X @ beta
    xu = X * u[:, None]
    s = xu.T @ xu
    for lag in range(1, lags + 1):
        w = 1 - lag / (lags + 1)
        g = xu[lag:].T @ xu[:-lag]
        s += w * (g + g.T)
    cov = xtx_inv @ s @ xtx_inv
    se = float(np.sqrt(cov[1, 1]))
    t = float(beta[1] / se) if se > 0 else np.nan
    return {"n": n, "beta": float(beta[1]), "se": se, "t": t, "p": float(2 * stats.t.sf(abs(t), n - 2))}


def quantile_edges(values: pd.Series, q: int = 5) -> np.ndarray:
    v = pd.Series(values).dropna()
    edges = np.unique(np.quantile(v, np.linspace(0, 1, q + 1)))
    return edges


def assign_bucket(values: pd.Series, edges: np.ndarray) -> pd.Series:
    if len(edges) < 3:
        return pd.Series(np.nan, index=values.index)
    inner = edges[1:-1]
    return pd.Series(np.searchsorted(inner, values.to_numpy(), side="right") + 1, index=values.index).where(values.notna())


def monotonicity(medians: pd.Series) -> float:
    m = medians.dropna()
    return stats.spearmanr(m.index, m.values).statistic if len(m) >= 3 else np.nan


def rolling_spearman(dates: pd.Series, x: pd.Series, y: pd.Series, years: int = 3, step: str = "ME",
                     min_obs: int = 60) -> pd.DataFrame:
    data = pd.DataFrame({"date": pd.to_datetime(dates), "x": x, "y": y}).dropna()
    rows = []
    for end in pd.date_range(data.date.min() + pd.DateOffset(years=years), data.date.max(), freq=step):
        w = data.loc[data.date.between(end - pd.DateOffset(years=years), end)]
        if len(w) >= min_obs:
            rows.append({"window_end": end, "rho": stats.spearmanr(w.x, w.y).statistic, "n": len(w)})
    return pd.DataFrame(rows)


def evidence_grade(q20: float, q_any: float, rho_sign_roll_same: bool, rolling_sign_share: float) -> str:
    """Grading rule (fixed before looking at 2026):
    relatively_robust: 20D q<0.05, same sign after roll exclusion, >=65% of 3Y windows share the sign.
    usable: some horizon q<0.10 and same sign after roll exclusion.
    weak: otherwise."""
    if pd.notna(q20) and q20 < 0.05 and rho_sign_roll_same and rolling_sign_share >= 0.65:
        return "relatively robust"
    if pd.notna(q_any) and q_any < 0.10 and rho_sign_roll_same:
        return "usable"
    return "weak"


# ---------------------------------------------------------------- interactions
def interaction_cells(frame: pd.DataFrame, a: str, b: str, target: str, *, min_n: int = 20,
                      permutations: int = 500, bootstrap: int = 1000, seed: int = 0) -> pd.DataFrame:
    """Median forward return per (a, b) cell versus the unconditional median.

    Permutation shuffles the target across rows to test whether |cell median - overall median|
    is unusual; bootstrap gives a 95% interval for the cell median. Labels:
    supported (perm p<0.05 and CI excludes overall median), exploratory (perm p<0.20),
    unstable (otherwise), insufficient (N<min_n)."""
    rng = np.random.default_rng(seed)
    data = frame[[a, b, target]].dropna()
    overall = data[target].median()
    y = data[target].to_numpy()
    rows = []
    for (va, vb), cell in data.groupby([a, b]):
        n = len(cell)
        row = {"factor_a": a, "bucket_a": va, "factor_b": b, "bucket_b": vb, "n": n,
               "median": cell[target].median(), "vs_unconditional": cell[target].median() - overall}
        if n < min_n:
            row.update(perm_p=np.nan, ci_low=np.nan, ci_high=np.nan, label="insufficient")
            rows.append(row)
            continue
        observed = abs(row["vs_unconditional"])
        null = np.array([abs(np.median(rng.choice(y, n, replace=False)) - overall) for _ in range(permutations)])
        perm_p = (np.sum(null >= observed) + 1) / (permutations + 1)
        vals = cell[target].to_numpy()
        boots = np.array([np.median(rng.choice(vals, n, replace=True)) for _ in range(bootstrap)])
        lo, hi = np.quantile(boots, [0.025, 0.975])
        excludes = overall < lo or overall > hi
        label = "supported" if perm_p < 0.05 and excludes else "exploratory" if perm_p < 0.20 else "unstable"
        row.update(perm_p=perm_p, ci_low=lo, ci_high=hi, label=label)
        rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- technicals
def technical_indicators(prices: pd.DataFrame) -> pd.DataFrame:
    out = prices[["date", "Open", "High", "Low", "Close", "Volume"]].copy()
    out["date"] = pd.to_datetime(out["date"])
    out = out.dropna(subset=["High", "Low", "Close"]).sort_values("date").drop_duplicates("date").reset_index(drop=True)
    c = out["Close"]
    for w in (5, 20, 60, 120, 200):
        out[f"MA{w}"] = c.rolling(w, min_periods=w).mean()
    d = c.diff()
    gain = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    loss = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    out["RSI14"] = 100 - 100 / (1 + gain / loss.replace(0, np.nan))
    ema12 = c.ewm(span=12, adjust=False, min_periods=12).mean()
    ema26 = c.ewm(span=26, adjust=False, min_periods=26).mean()
    out["MACD"] = ema12 - ema26
    out["MACD_signal"] = out["MACD"].ewm(span=9, adjust=False, min_periods=9).mean()
    out["MACD_hist"] = out["MACD"] - out["MACD_signal"]
    mid = c.rolling(20, min_periods=20).mean()
    sd = c.rolling(20, min_periods=20).std(ddof=1)
    out["BB_mid"], out["BB_up"], out["BB_low"] = mid, mid + 2 * sd, mid - 2 * sd
    out["BB_width"] = (out["BB_up"] - out["BB_low"]) / mid
    tr = pd.concat([out.High - out.Low, (out.High - c.shift()).abs(), (out.Low - c.shift()).abs()], axis=1).max(axis=1)
    out["ATR14"] = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    return out


def weekly_bars(daily: pd.DataFrame) -> pd.DataFrame:
    w = daily.set_index("date").resample("W-FRI").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna(subset=["Close"])
    w = w.reset_index()
    for m in (20, 60, 120):
        w[f"MA{m}"] = w["Close"].rolling(m, min_periods=m).mean()
    return w


def support_resistance(ind: pd.DataFrame) -> dict:
    d = ind.dropna(subset=["High", "Low", "Close"]).reset_index(drop=True)
    hi = d.High.eq(d.High.rolling(11, center=True).max())
    lo = d.Low.eq(d.Low.rolling(11, center=True).min())
    hi.iloc[-5:] = False
    lo.iloc[-5:] = False
    recent = d.index >= len(d) - 504
    close = float(d.Close.iloc[-1])
    res = d.loc[hi & recent & d.High.gt(close), "High"].sort_values()
    sup = d.loc[lo & recent & d.Low.lt(close), "Low"].sort_values(ascending=False)
    x = np.arange(60)
    slope, intercept = np.polyfit(x, d.Close.tail(60).to_numpy(), 1)
    return {
        "current_close": close,
        "horizontal_support": float(sup.iloc[0]) if len(sup) else np.nan,
        "horizontal_resistance": float(res.iloc[0]) if len(res) else np.nan,
        "breakout_20d": float(d.High.shift(1).rolling(20).max().iloc[-1]),
        "breakdown_20d": float(d.Low.shift(1).rolling(20).min().iloc[-1]),
        "range_high_60d": float(d.High.shift(1).rolling(60).max().iloc[-1]),
        "range_low_60d": float(d.Low.shift(1).rolling(60).min().iloc[-1]),
        "trendline_60d": float(intercept + slope * 59), "trend_slope_60d": float(slope),
        "atr14": float(d.ATR14.iloc[-1]),
    }


def fibonacci(ind: pd.DataFrame, lookback: int = 252) -> pd.DataFrame:
    d = ind.tail(lookback)
    hi_i, lo_i = d.High.idxmax(), d.Low.idxmin()
    hi, lo = float(d.loc[hi_i, "High"]), float(d.loc[lo_i, "Low"])
    down = d.loc[hi_i, "date"] < d.loc[lo_i, "date"]
    rows = []
    for r in (0.236, 0.382, 0.5, 0.618, 0.786):
        level = lo + r * (hi - lo) if down else hi - r * (hi - lo)
        rows.append({"direction": "downswing" if down else "upswing", "swing_high": hi,
                     "swing_high_date": d.loc[hi_i, "date"], "swing_low": lo, "swing_low_date": d.loc[lo_i, "date"],
                     "retracement": r, "level": level})
    return pd.DataFrame(rows)


def technical_state(daily: pd.DataFrame, weekly: pd.DataFrame, lv: dict) -> list[dict]:
    cur, prev, wk = daily.iloc[-1], daily.iloc[-2], weekly.iloc[-1]

    def trend(close, ma20, ma60):
        if close > ma20 > ma60:
            return "상승"
        if close < ma20 < ma60:
            return "약세"
        return "횡보"
    if cur.RSI14 >= 70:
        mom = "과매수"
    elif cur.RSI14 <= 30:
        mom = "과매도"
    elif cur.MACD_hist > 0 and cur.MACD_hist > prev.MACD_hist:
        mom = "가속"
    elif cur.MACD_hist < prev.MACD_hist:
        mom = "둔화"
    else:
        mom = "중립"
    width = daily.BB_width.tail(252).dropna()
    wp = float(width.le(cur.BB_width).mean())
    vol = "압축" if wp <= 0.2 else "확대" if wp >= 0.8 else "정상"
    atr = cur.ATR14
    if cur.Close > lv["breakout_20d"]:
        loc = "20일 돌파"
    elif cur.Close < lv["breakdown_20d"]:
        loc = "20일 이탈"
    elif abs(cur.Close - lv["horizontal_support"]) <= 0.5 * atr:
        loc = "지지 부근"
    elif abs(cur.Close - lv["horizontal_resistance"]) <= 0.5 * atr:
        loc = "저항 부근"
    else:
        loc = "범위 중간"
    return [
        {"dimension": "주봉 추세", "state": trend(wk.Close, wk.MA20, wk.MA60),
         "observation": f"주봉 종가 {wk.Close:.3f}  MA20 {wk.MA20:.3f}  MA60 {wk.MA60:.3f}"},
        {"dimension": "일봉 추세", "state": trend(cur.Close, cur.MA20, cur.MA60),
         "observation": f"종가 {cur.Close:.3f}  MA20 {cur.MA20:.3f}  MA60 {cur.MA60:.3f}"},
        {"dimension": "모멘텀", "state": mom, "observation": f"RSI14 {cur.RSI14:.1f}  MACD 히스토그램 {cur.MACD_hist:.3f}"},
        {"dimension": "변동성", "state": vol, "observation": f"BB width 1년 내 {wp*100:.1f} 백분위  ATR14 {atr:.3f}"},
        {"dimension": "위치", "state": loc,
         "observation": f"가까운 지지 {lv['horizontal_support']:.3f}  가까운 저항 {lv['horizontal_resistance']:.3f}"},
    ]


@dataclass
class Plan:
    name: str
    trigger: str
    entry_low: float
    entry_high: float
    stop: float
    target1: float
    target2: float

    @property
    def entry(self) -> float:
        return (self.entry_low + self.entry_high) / 2

    def r(self, target: float) -> float:
        return abs(target - self.entry) / abs(self.entry - self.stop)


def trade_plans(daily: pd.DataFrame, lv: dict) -> tuple[Plan, Plan]:
    """Same rules as the team NG Part 3: entry 0.05-0.25 ATR beyond the 60-session range edge,
    stop 0.5 ATR back inside the range; long targets are confirmed swing highs above entry (else
    0.382/0.618 range extensions); short targets are 0.382/0.618 range extensions.
    Silver addition: target 1 must sit at least 1 ATR beyond entry, so a swing high a few cents
    above the trigger is not used as a target."""
    atr, up, low = lv["atr14"], lv["range_high_60d"], lv["range_low_60d"]
    width = up - low
    entry_long = up + 0.15 * atr
    highs = daily.High[daily.High.eq(daily.High.rolling(11, center=True).max())]
    cands = sorted({float(x) for x in highs[highs > entry_long + atr].tail(30)})
    t1l = cands[0] if cands else up + 0.382 * width
    t2l = next((x for x in cands if x > t1l + 0.25 * atr), up + 0.618 * width)
    long = Plan("조건부 롱", f"일봉 종가 {up:.3f} 초과 후 유지 또는 재시험",
                up + 0.05 * atr, up + 0.25 * atr, up - 0.5 * atr, t1l, t2l)
    short = Plan("조건부 숏", f"일봉 종가 {low:.3f} 미만 후 유지 또는 재시험",
                 low - 0.25 * atr, low - 0.05 * atr, low + 0.5 * atr, low - 0.382 * width, low - 0.618 * width)
    return long, short
