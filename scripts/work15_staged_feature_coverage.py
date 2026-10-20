"""Read-only MNQ staging feature coverage under a RESEARCH clock hypothesis.

This is a feasibility check only. No side effects, broker access, credentials,
model prediction, ledger writes, or permissions to use uncertified data in live
Work15 features.
"""
from __future__ import annotations
import argparse,json,sqlite3
from pathlib import Path
import pandas as pd
from services.trading.ls_mnq_history import DEFAULT_ARCHIVE
from services.trading.bplus.work12.data import resample_complete

def analyze(path=DEFAULT_ARCHIVE,contract='MNQZ26'):
    result={'contract':contract,'clock_hypothesis':'AMERICA_CHICAGO_END_UNATTESTED',
        'history_certified':False,'execution_permitted':False,
        'model_input_admitted':False}
    path=Path(path)
    if not path.is_file():
        return {**result,'status':'BLOCKED','reason':'STAGING_NOT_FOUND'}
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
        rows=db.execute("""SELECT local_date,local_time,o,h,l,c,volume
            FROM raw_bars WHERE contract=? AND interval_minutes=1
            ORDER BY local_date,local_time""",(contract,)).fetchall()
        revisions=db.execute("""SELECT COUNT(*) FROM bar_revisions
            WHERE contract=? AND interval_minutes=1""",(contract,)).fetchone()[0]
    if not rows:return {**result,'status':'BLOCKED','reason':'NO_STAGED_BARS'}
    stamps=pd.to_datetime([r[0]+r[1] for r in rows],format='%Y%m%d%H%M%S')
    # Hypothesis only: o3103 Chicago local END labels. Do not infer an
    # exchange attestation from coincident regular-session boundaries.
    end=stamps.tz_localize('America/Chicago',ambiguous='NaT',nonexistent='NaT').tz_convert('UTC')
    if end.isna().any():
        return {**result,'status':'BLOCKED','reason':'AMBIGUOUS_PROVIDER_CLOCK'}
    start=end-pd.Timedelta(minutes=1)
    if start.duplicated().any():
        return {**result,'status':'BLOCKED','reason':'DUPLICATE_MINUTE_LABELS'}
    z=pd.DataFrame([tuple(float(x) for x in r[2:]) for r in rows],
                   columns=['open','high','low','close','volume'],index=start)
    delta=z.index.to_series().diff().dt.total_seconds()
    z['segment']=(delta!=60).cumsum().to_numpy()
    m15=resample_complete(z,15)
    if len(m15):
        groups=(m15.index.to_series().diff()!=pd.Timedelta(minutes=15)).cumsum()
        lengths=m15.groupby(groups).size()
        maximum=int(lengths.max())
    else:maximum=0
    # Actual code groups by New York *calendar* date (not Globex session).
    # One completed close is required for each of 21 distinct dates.
    days=z.index.tz_convert('America/New_York').normalize()
    daily_count=int(days.nunique())
    result.update(status='RESEARCH_FEASIBILITY_ONLY',
                  staged_minutes=len(z),revised_variants=int(revisions),
                  complete_m15_candles=len(m15),
                  maximum_contiguous_m15_candles=maximum,
                  m15_warmup_candidate=maximum>=35,
                  distinct_et_calendar_dates=daily_count,
                  day_context_candidate=daily_count>=21,
                  last_staged_end_utc=end[-1].isoformat(),
                  blockers=['UNATTESTED_BROKER_CHART_TIME_CONVENTION',
                            'UNVERIFIED_SESSION_AND_ROLL',
                            'UNRESOLVED_OVC_CHART_AGGREGATION',
                            'NO_LIVE_EXECUTION_INPUT_PROMOTION'])
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--archive',default=str(DEFAULT_ARCHIVE))
    args=p.parse_args()
    print(json.dumps(analyze(args.archive),indent=2,ensure_ascii=False))
if __name__=='__main__':main()
