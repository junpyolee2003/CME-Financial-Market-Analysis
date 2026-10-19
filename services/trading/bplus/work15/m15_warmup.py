"""Conservative research-only 15-minute segment warmup diagnostic.

Count only complete 15-minute windows in a continuous price segment.
Never fill missing data or promote unverifiable inputs to production.
"""
import pandas as pd
from services.trading.bplus.work12.data import resample_complete

REQUIRED_M15_BARS=35

def diagnose_m15(z,decision_at):
    if z.empty or z.index.tz is None:
        return {"status":"BLOCKED","reason":"NO_TIMESTAMPED_MINUTE_DATA",
                "required_complete_m15_bars":REQUIRED_M15_BARS}
    m=z.copy()
    m["segment"]=(m.index.to_series().diff().dt.total_seconds()!=60).cumsum().to_numpy()
    b=resample_complete(m,15)
    cut=pd.Timestamp(decision_at)
    if cut.tzinfo is None:raise ValueError("DECISION_CLOCK_REQUIRED")
    b=b[b.index<=cut]
    if len(b)==0:
        count=0
    else:
        ends=b.index
        consecutive=(ends.to_series().diff().dt.total_seconds()!=900).cumsum()
        count=int((consecutive==consecutive.iloc[-1]).sum())
    missing=max(0,REQUIRED_M15_BARS-count)
    return {"status":"M15_WARMUP_READY" if missing==0 else "INSUFFICIENT_M15_WARMUP",
            "required_complete_m15_bars":REQUIRED_M15_BARS,
            "continuous_complete_m15_bars":count,
            "additional_complete_m15_bars":missing,
            "minimum_contiguous_minutes_remaining":missing*15,
            "last_complete_m15_at":b.index[-1].isoformat() if len(b) else None,
            "execution_permitted":False}
