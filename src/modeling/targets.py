from __future__ import annotations

import numpy as np
import pandas as pd

RESEARCH_END=pd.Timestamp("2025-12-31",tz="UTC");OOS_START=pd.Timestamp("2026-01-01",tz="UTC")


def build_research_targets(prices: pd.DataFrame,date_col="date",price_col="Close") -> pd.DataFrame:
    frame=prices[[date_col,price_col]].copy();frame[date_col]=pd.to_datetime(frame[date_col],utc=True);frame=frame.dropna().sort_values(date_col).drop_duplicates(date_col)
    price=pd.to_numeric(frame[price_col],errors="coerce");out=pd.DataFrame({"observation_time":frame[date_col],"target_reference_time":frame[date_col],"reference_price":price})
    for horizon in (5,10,20):
        out[f"target_{horizon}d"]=price.shift(-horizon)/price-1
        out[f"target_{horizon}d_session"]=frame[date_col].shift(-horizon)
    periods=frame[date_col].dt.tz_localize(None).dt.to_period("M")
    last_rows=frame.groupby(periods,sort=True).tail(1)
    month_last=pd.Series(
        pd.to_numeric(last_rows[price_col],errors="coerce").to_numpy(),
        index=last_rows[date_col].dt.tz_localize(None).dt.to_period("M"),
    )
    for offset in range(4):
        target=[];target_date=[]
        for period,current in zip(periods,price):
            destination=period+offset;value=month_last.get(destination,np.nan)
            target.append(float(value/current-1) if pd.notna(value) and current else np.nan)
            rows=frame.loc[periods.eq(destination),date_col];target_date.append(rows.iloc[-1] if len(rows) else pd.NaT)
        out[f"target_ME{offset}"]=target;out[f"target_ME{offset}_session"]=target_date
    out["research_or_oos"]=np.where(out["observation_time"]<OOS_START,"DEVELOPMENT","FINAL_OOS_LOCKED")
    out["valid_for_model_development"]=out["observation_time"]<OOS_START
    target_cols=[f"target_{h}d" for h in (5,10,20)]+[f"target_ME{i}" for i in range(4)]
    # The lock applies to outcome time, not merely the row's observation time.
    # Thus late-2025 rows whose forward window reaches 2026 are also hidden.
    for target in target_cols:
        outcome_time=pd.to_datetime(out[f"{target}_session"],utc=True)
        out.loc[outcome_time.ge(OOS_START) | ~out["valid_for_model_development"],target]=np.nan
    out["target_source_role"]="HISTORICAL_CONTINUOUS_AUXILIARY";out["target_validity"]="VALID_FOR_RESEARCH_FORECAST_TARGETS_ONLY";out["pnl_validity"]="NOT_VALID_FOR_EXACT_FUTURES_PNL"
    return out
