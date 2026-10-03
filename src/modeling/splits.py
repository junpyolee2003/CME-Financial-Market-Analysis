from __future__ import annotations

import pandas as pd


def expanding_walk_forward_folds(asset: str,observations: pd.Series,*,minimum_training_years=5,research_end="2025-12-31",eligible_feature_count=0,excluded_feature_count=0) -> pd.DataFrame:
    dates=pd.to_datetime(observations,utc=True).sort_values();start_year=int(dates.dt.year.min());end_year=pd.Timestamp(research_end).year;rows=[]
    for validation_year in range(start_year+minimum_training_years,end_year+1):
        train_start=pd.Timestamp(f"{start_year}-01-01",tz="UTC");train_end=pd.Timestamp(f"{validation_year-1}-12-31",tz="UTC")
        validation_start=pd.Timestamp(f"{validation_year}-01-01",tz="UTC");validation_end=pd.Timestamp(f"{validation_year}-12-31",tz="UTC")
        n_train=int(dates.between(train_start,train_end).sum());n_validation=int(dates.between(validation_start,validation_end).sum())
        rows.append({"asset":asset,"fold_id":f"{asset}_{validation_year}","train_start":train_start.date().isoformat(),"train_end":train_end.date().isoformat(),"validation_start":validation_start.date().isoformat(),"validation_end":validation_end.date().isoformat(),"n_train":n_train,"n_validation":n_validation,"eligible_feature_count":eligible_feature_count,"excluded_feature_count":excluded_feature_count,"reason":"EXPANDING_PRE_2026_DEVELOPMENT" if n_validation else "NO_VALIDATION_ROWS"})
    return pd.DataFrame(rows)
