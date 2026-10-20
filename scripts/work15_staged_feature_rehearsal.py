"""Offline, READ-ONLY Work15 staged-data feature computation rehearsal.

This deliberately does NOT write to the observations journal, load any model,
create signals, attest provider clocks, or grant trading permissions. It checks
whether the actual Work12/Work15 feature pipeline can consume the historical
minute shape under an explicitly uncertified Chicago-END hypothesis.
"""
from __future__ import annotations
import argparse,json,sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
from services.trading.ls_mnq_history import DEFAULT_ARCHIVE
from services.trading.bplus.work15.features import minute_features

def rehearse(path=DEFAULT_ARCHIVE, contract='MNQZ26'):
    result=dict(contract=contract,status='BLOCKED',history_certified=False,
                execution_permitted=False,model_input_admitted=False,
                hypothesis='CHICAGO_END_RESEARCH_ONLY')
    path=Path(path)
    if not path.is_file():return {**result,'reason':'STAGING_NOT_FOUND'}
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
        rows=db.execute("""SELECT local_date,local_time,o,h,l,c,volume
              FROM raw_bars WHERE contract=? AND interval_minutes=1
              ORDER BY local_date,local_time""",(contract,)).fetchall()
        revisions=db.execute("""SELECT COUNT(*) FROM bar_revisions
              WHERE contract=? AND interval_minutes=1""",(contract,)).fetchone()[0]
    if not rows:return {**result,'reason':'NO_STAGED_BARS'}
    if revisions:return {**result,'reason':'UNRESOLVED_HISTORY_REVISIONS', 'revisions':revisions}
    stamps=pd.to_datetime([r[0]+r[1] for r in rows],format='%Y%m%d%H%M%S')
    ends=stamps.tz_localize('America/Chicago',ambiguous='NaT',nonexistent='NaT').tz_convert('UTC')
    if ends.isna().any():return {**result,'reason':'AMBIGUOUS_STAGING_CLOCK'}
    starts=ends-pd.Timedelta(minutes=1)
    if starts.duplicated().any():return {**result,'reason':'DUPLICATE_STAGING_LABELS'}
    z=pd.DataFrame([[float(v) for v in r[2:]] for r in rows],
                   columns=['open','high','low','close','volume'],index=starts)
    if not np.isfinite(z.to_numpy()).all():
        return {**result,'reason':'NONFINITE_STAGED_PRICE'}
    try:
        x=minute_features(z)
    except (ValueError,TypeError,KeyError,IndexError) as exc:
        return {**result,'reason':'FEATURE_CALCULATION_FAILED',
                'error_class':type(exc).__name__}
    warm=x[(x.index.minute%15==0)&x.warm]
    finite_day=(warm['own_vol20'].notna()&warm['own_trend20'].notna()) if len(warm) else pd.Series(dtype=bool)
    return {**result,'status':'RESEARCH_COMPUTATION_ONLY',
            'staged_minutes':len(z),'computed_5m_rows':len(x),
            'warm_15m_decisions':len(warm),
            'warm_decisions_with_daily_context':int(finite_day.sum()),
            'last_warm_decision_utc':warm.index[-1].isoformat() if len(warm) else None,
            'blockers':['HISTORY_CLOCK_UNATTESTED','OVC_O3103_AGGREGATION_MISMATCH',
                        'STAGING_NOT_ADMITTED_TO_LIVE_MODEL']}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--archive',default=str(DEFAULT_ARCHIVE))
    args=p.parse_args()
    print(json.dumps(rehearse(args.archive),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
