"""Governed historical event studies using only tracked timestamp histories."""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

from .fdr import benjamini_hochberg

POLITICAL = {"US_ELECTION", "US_LEGISLATION", "US_FISCAL", "US_TRADE_POLICY", "US_SANCTIONS", "EXECUTIVE_ACTION", "US_REGULATION", "GEOPOLITICAL_POLICY"}


def _events(root: Path) -> dict[str, pd.DatetimeIndex]:
    macro = pd.read_csv(root / "data/raw/alfred/release_calendar.csv", encoding="utf-8-sig")
    macro_dates = pd.to_datetime(macro.loc[macro["is_true_first_release"].eq(True), "first_release_date"], utc=True, errors="coerce").dropna()
    cftc_dates = []
    for path in sorted((root / "data/raw/cftc").rglob("*.csv")):
        frame = pd.read_csv(path, encoding="utf-8-sig", usecols=lambda c: c == "release_date", low_memory=False)
        if "release_date" in frame: cftc_dates.extend(pd.to_datetime(frame["release_date"], utc=True, errors="coerce").dropna().tolist())
    eia_dates = []
    for path in sorted((root / "data/raw/eia").glob("*.W.csv")):
        frame = pd.read_csv(path, encoding="utf-8-sig", usecols=["date"])
        eia_dates.extend((pd.to_datetime(frame["date"], utc=True, errors="coerce") + pd.Timedelta(days=7)).dropna().tolist())
    cutoff = pd.Timestamp("2025-12-31", tz="UTC")
    return {
        "MACRO": pd.DatetimeIndex(sorted(set(d for d in macro_dates if d <= cutoff))),
        "POSITIONING": pd.DatetimeIndex(sorted(set(d for d in cftc_dates if d <= cutoff))),
        "ENERGY": pd.DatetimeIndex(sorted(set(d for d in eia_dates if d <= cutoff))),
    }


def _price(root: Path, asset: str) -> pd.Series:
    frame = pd.read_csv(root / f"data/raw/yfinance/{asset}_F_continuous_aux.csv", encoding="utf-8-sig", usecols=["date", "Close"])
    return pd.Series(pd.to_numeric(frame.Close, errors="coerce").to_numpy(), index=pd.to_datetime(frame.date, utc=True)).dropna().sort_index().loc[:"2025-12-31"]


def run_event_studies(root: Path, registry: dict, windows: list[int], minimum_test: int, context_minimum: int, seed: int = 42):
    histories = _events(root); statuses = []
    for family in registry["families"]:
        name = family["event_family"]; n = len(histories.get(name, []))
        if name not in histories:
            status = "EVENT_CONTEXT_ONLY" if name in POLITICAL or family["model_eligibility"] == "EVENT_CONTEXT_ONLY" else "DEFERRED_SOURCE"
        elif n < context_minimum: status = "INSUFFICIENT_SAMPLE"
        elif n < minimum_test or name == "ENERGY": status = "EVENT_CONTEXT_ONLY"
        else: status = "STATISTICALLY_TESTED"
        statuses.append({"event_family": name, "registered_model_eligibility": family["model_eligibility"], "tracked_event_count": n, "part6b_status": status, "consensus": None, "surprise": None, "directional_effect": None, "political_direction_mapping": None, "result_available_at_required": name == "US_ELECTION", "limitations": "No ad-hoc web events; association only"})
    results = []
    rng = np.random.default_rng(seed)
    status_map = {row["event_family"]: row["part6b_status"] for row in statuses}
    for family, dates in histories.items():
        for asset in ["NQ", "GC", "SI", "CL", "NG"]:
            price = _price(root, asset); locations = price.index.searchsorted(dates)
            locations = sorted(set(int(i) for i in locations if 0 <= i < len(price)))
            for window in windows:
                values = []
                for loc in locations:
                    destination = loc + window
                    if window < 0:
                        start, end = destination, loc
                    else:
                        start, end = loc, destination
                    if start >= 0 and end < len(price) and price.iloc[start] != 0:
                        values.append(float(price.iloc[end] / price.iloc[start] - 1))
                n = len(values); arr = np.asarray(values)
                raw_p = np.nan
                if status_map[family] == "STATISTICALLY_TESTED" and n >= minimum_test:
                    signs = rng.choice([-1.0, 1.0], size=(999, n)); null = (signs * arr).mean(axis=1)
                    raw_p = float((1 + np.sum(np.abs(null) >= abs(arr.mean()))) / 1000)
                results.append({"asset": asset, "event_family": family, "window": f"T{window:+d}D" if window else "T", "n_events": n, "mean_return": float(arr.mean()) if n else np.nan, "median_return": float(np.median(arr)) if n else np.nan, "mean_absolute_return": float(np.abs(arr).mean()) if n else np.nan, "realized_volatility_change": float(arr.std(ddof=1)) if n > 1 else np.nan, "drawdown_statistic": float(arr.min()) if n else np.nan, "raw_p": raw_p, "sample_status": status_map[family], "causal_claim": False})
    result = pd.DataFrame(results); result["bh_q"] = benjamini_hochberg(result["raw_p"])
    summary = result.groupby(["asset", "event_family"], sort=True).agg(n_windows=("window", "size"), maximum_event_count=("n_events", "max"), minimum_bh_q=("bh_q", "min"), status=("sample_status", "first")).reset_index()
    return pd.DataFrame(statuses), result, summary
