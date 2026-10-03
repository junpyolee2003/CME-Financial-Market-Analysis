from __future__ import annotations

from pathlib import Path
import pandas as pd
from .targets import build_research_targets

ROOT=Path(__file__).resolve().parents[2];SYMBOLS={a:f"{a}_F" for a in ["NQ","GC","SI","CL","NG"]}


def load_auxiliary_prices(asset: str) -> pd.DataFrame:
    return pd.read_csv(ROOT/f"data/raw/yfinance/{SYMBOLS[asset]}_continuous_aux.csv",encoding="utf-8-sig")


def build_minimal_matrix(asset: str) -> pd.DataFrame:
    prices=load_auxiliary_prices(asset);targets=build_research_targets(prices)
    targets.insert(0,"asset",asset);targets["feature_cutoff_time"]=targets["observation_time"]
    targets["regime"]=None;targets["feature_lineage"]="PRICE_TARGET_ONLY_NO_FEATURE_SELECTION";targets["PIT_flags"]="TARGETS_HIDDEN_2026"
    return targets
