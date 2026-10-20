"""Add available-at bounded historical daily features to frozen research rows.

Existing Work13/14 daily cache is not a current o3103 bar feed. Never
overwrite o3103 price columns or use future daily rows; no filling missing
minute bars, fitting models, or orders.
"""
from pathlib import Path
import numpy as np
import pandas as pd

DEFAULT_ROOT=Path('/home/junpyo_lee2003/mnq-research/work13-14-28day-20250707-v2/features')

def attach_daily_context(row,root=DEFAULT_ROOT):
    if len(row)!=1 or row.index.tz is None:
        raise ValueError('SINGLE_AWARE_DECISION_REQUIRED')
    source=Path(root).expanduser()/'cache/daily.pkl'
    base={'historical_daily_attached':False,'historical_daily_source':str(source),
          'historical_daily_used_as_live_o3103_price':False}
    if not source.is_file():
        return row,{**base,'reason':'HISTORICAL_DAILY_CACHE_MISSING'}
    daily=pd.read_pickle(source)
    if not isinstance(daily.index,pd.DatetimeIndex) or daily.index.tz is None or not daily.index.is_monotonic_increasing:
        return row,{**base,'reason':'DAILY_INDEX_INVALID'}
    if daily.index.has_duplicates:
        return row,{**base,'reason':'DAILY_DUPLICATE_AVAILABILITY'}
    at=row.index[-1]
    prior=daily.loc[daily.index<=at]
    if prior.empty:
        return row,{**base,'reason':'NO_CAUSALLY_AVAILABLE_DAILY_ROW'}
    last=prior.iloc[-1]
    # Cache index is Work12 research assumed daily availability (not certified provider receipt).
    columns=[c for c in daily.columns if c.startswith(('d_','seq_'))]
    out=row.copy()
    applied=[];filled_missing=[]
    for name in columns:
        # Research-only supplier daily indicators: the live minute-only frame
        # contains d_* placeholders from a deliberately empty dummy daily row.
        # Replace ONLY finite-valued historical daily context placeholders,
        # never overwrite finite model inputs or o3103 OHLC features.
        if name in out.columns:
            if not name.startswith('d_') or pd.notna(out[name].iloc[0]):
                continue
            target='filled_missing'
        else:
            target='applied'
        v=last[name]
        if isinstance(v,(int,float,np.integer,np.floating)) and np.isfinite(v):
            out[name]=float(v)
            if target=='filled_missing':filled_missing.append(name)
            else:applied.append(name)
    out['daily_available_at']=prior.index[-1]
    return out,{**base,'historical_daily_attached':True,
        'research_availability_assumption':True,
        'historical_daily_available_at':prior.index[-1].isoformat(),
        'source_date':str(last.get('source_date','')),
        'historical_daily_columns_added':len(applied),
        'historical_daily_nan_placeholders_filled':filled_missing,
        'last_daily_age_hours':round((at-prior.index[-1]).total_seconds()/3600,2)}
