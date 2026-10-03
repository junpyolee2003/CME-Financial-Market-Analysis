"""Pre-2026 cross-asset association validation; never causal."""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import pearsonr

from .fdr import benjamini_hochberg


def _price(root: Path, symbol: str) -> pd.Series:
    frame = pd.read_csv(root / f"data/raw/yfinance/{symbol}_continuous_aux.csv", encoding="utf-8-sig", usecols=["date", "Close"])
    index = pd.to_datetime(frame["date"], utc=True); values = pd.to_numeric(frame["Close"], errors="coerce")
    return pd.Series(values.to_numpy(), index=index, name=symbol).sort_index().loc[:"2025-12-31"]


def _fred(root: Path, series: str) -> pd.Series:
    frame = pd.read_csv(root / f"data/raw/fred/{series}.csv", encoding="utf-8-sig")
    return pd.Series(pd.to_numeric(frame["value"], errors="coerce").to_numpy(), index=pd.to_datetime(frame["date"], utc=True), name=series).sort_index().loc[:"2025-12-31"]


def _corr(x, y):
    both = pd.concat([x, y], axis=1, join="inner").dropna()
    if len(both) < 3: return np.nan, np.nan, len(both)
    value, p = pearsonr(both.iloc[:, 0], both.iloc[:, 1]); return float(value), float(p), len(both)


def run_cross_asset(root: Path, windows: list[int], lags: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    prices = {asset: _price(root, f"{asset}_F") for asset in ["NQ", "GC", "SI", "CL", "NG"]}
    aux = {"DXY": _price(root, "DX-Y.NYB"), "COPPER": _price(root, "HG_F"), "VIX": _fred(root, "VIXCLS"), "REAL_YIELD": _fred(root, "DFII10")}
    returns = {name: series.pct_change(fill_method=None) for name, series in {**prices, **{k: v for k, v in aux.items() if k not in {"VIX", "REAL_YIELD"}}}.items()}
    returns["VIX"] = aux["VIX"].pct_change(fill_method=None); returns["REAL_YIELD"] = aux["REAL_YIELD"].diff()
    aligned_ratio = pd.concat([prices["GC"], prices["SI"]], axis=1).dropna(); ratio = aligned_ratio.iloc[:, 0] / aligned_ratio.iloc[:, 1]
    returns["GOLD_SILVER_RATIO"] = ratio.pct_change(fill_method=None)
    contexts = [
        ("REAL_YIELD_GC", "REAL_YIELD", "GC"), ("DXY_GC", "DXY", "GC"), ("GC_SI", "GC", "SI"),
        ("GOLD_SILVER_RATIO_SI", "GOLD_SILVER_RATIO", "SI"), ("COPPER_SI", "COPPER", "SI"),
        ("COPPER_NQ", "COPPER", "NQ"), ("VIX_NQ", "VIX", "NQ"), ("WTI_RATES", "CL", "REAL_YIELD"),
    ]
    validation, leadlag = [], []
    for context, left, right in contexts:
        pair = pd.concat([returns[left], returns[right]], axis=1, join="inner").dropna()
        pair.columns = ["left", "right"]
        for window in windows:
            rolling = pair.left.rolling(window).corr(pair.right).dropna()
            validation.append({"context": context, "left_series": left, "right_series": right, "analysis": f"rolling_correlation_{window}D", "n": len(rolling), "value": float(rolling.mean()) if len(rolling) else np.nan, "latest_pre2026_value": float(rolling.iloc[-1]) if len(rolling) else np.nan, "relationship_status": "DESCRIPTIVE_RELATIONSHIP", "causal_claim": False, "limitations": "Historical continuous auxiliary series where applicable"})
        relative = (1 + pair).cumprod(); divergence = (relative.left / relative.right).pct_change(20, fill_method=None)
        validation.append({"context": context, "left_series": left, "right_series": right, "analysis": "relative_strength_divergence_20D", "n": int(divergence.notna().sum()), "value": float(divergence.mean()), "latest_pre2026_value": float(divergence.dropna().iloc[-1]) if divergence.notna().any() else np.nan, "relationship_status": "DESCRIPTIVE_RELATIONSHIP", "causal_claim": False, "limitations": "Association only"})
        vol = pair.rolling(20).std().dropna(); value, p, n = _corr(vol.left, vol.right)
        validation.append({"context": context, "left_series": left, "right_series": right, "analysis": "volatility_spillover_association", "n": n, "value": value, "raw_p": p, "latest_pre2026_value": np.nan, "relationship_status": "DESCRIPTIVE_RELATIONSHIP", "causal_claim": False, "limitations": "Contemporaneous volatility association; no direction or causality"})
        for lag in lags:
            shifted = pair.left.shift(lag)
            value, p, n = _corr(shifted, pair.right)
            leadlag.append({"context": context, "left_series": left, "right_series": right, "lag_sessions": lag, "lag_convention": "POSITIVE_LEFT_SERIES_LEADS_RIGHT", "n": n, "association": value, "raw_p": p, "relationship_status": "DESCRIPTIVE_RELATIONSHIP", "causal_claim": False})
    lead = pd.DataFrame(leadlag); lead["bh_q"] = benjamini_hochberg(lead["raw_p"])
    return pd.DataFrame(validation), lead
