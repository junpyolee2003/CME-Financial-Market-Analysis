"""Point-in-time primitives: backward as-of alignment and prior-only transforms."""
from __future__ import annotations

import numpy as np
import pandas as pd


def backward_asof_join(observations: pd.DataFrame,releases: pd.DataFrame,*,observation_time="observation_time",available_at="available_at",by: str | None=None) -> pd.DataFrame:
    left=observations.copy();right=releases.copy()
    left[observation_time]=pd.to_datetime(left[observation_time],utc=True);right[available_at]=pd.to_datetime(right[available_at],utc=True)
    left=left.sort_values(([by] if by else [])+[observation_time]);right=right.sort_values(([by] if by else [])+[available_at])
    result=pd.merge_asof(left,right,left_on=observation_time,right_on=available_at,by=by,direction="backward",allow_exact_matches=True)
    matched=result[available_at].notna()
    if (result.loc[matched,available_at]>result.loc[matched,observation_time]).any(): raise AssertionError("future release consumed")
    return result


def forward_fill_known_state(frame: pd.DataFrame,*,value: str,available_at: str,observation_time: str="observation_time") -> pd.DataFrame:
    return backward_asof_join(frame[[observation_time]],frame[[available_at,value]].dropna(subset=[available_at]),observation_time=observation_time,available_at=available_at)


def expanding_prior_zscore(values: pd.Series,min_periods: int=20) -> pd.Series:
    numeric=pd.to_numeric(values,errors="coerce");prior=numeric.shift(1);mean=prior.expanding(min_periods=min_periods).mean();std=prior.expanding(min_periods=min_periods).std(ddof=0)
    return (numeric-mean)/std.replace(0,np.nan)


def training_only_zscore(train: pd.Series,values: pd.Series) -> pd.Series:
    numeric=pd.to_numeric(train,errors="coerce");mean=numeric.mean();std=numeric.std(ddof=0)
    return (pd.to_numeric(values,errors="coerce")-mean)/(std if std else np.nan)
