from __future__ import annotations

import numpy as np
import pandas as pd


def benchmark_fold(targets: pd.DataFrame,fold: pd.Series,target_col: str) -> list[dict]:
    times=pd.to_datetime(targets["observation_time"],utc=True);values=pd.to_numeric(targets[target_col],errors="coerce")
    train=values.loc[times.between(pd.Timestamp(fold.train_start,tz="UTC"),pd.Timestamp(fold.train_end,tz="UTC"))].dropna()
    valid=values.loc[times.between(pd.Timestamp(fold.validation_start,tz="UTC"),pd.Timestamp(fold.validation_end,tz="UTC"))].dropna()
    if valid.empty or train.empty:return []
    rows=[]
    for benchmark,prediction in [("B0_ZERO_RETURN",0.0),("B1_EXPANDING_HISTORICAL_MEAN",float(train.mean()))]:
        error=valid-prediction;denom=float(((valid-valid.mean())**2).sum())
        rows.append({"asset":fold.asset,"fold_id":fold.fold_id,"target":target_col,"benchmark":benchmark,"train_end":fold.train_end,"validation_end":fold.validation_end,"n_train":len(train),"n_validation":len(valid),"prediction_source":"TRAINING_ONLY","prediction":prediction,"mae":float(error.abs().mean()),"rmse":float(np.sqrt((error**2).mean())),"oos_r2":float(1-(error**2).sum()/denom) if denom else None,"directional_accuracy":float(((valid>0)==(prediction>0)).mean()),"includes_2026":False})
    return rows
