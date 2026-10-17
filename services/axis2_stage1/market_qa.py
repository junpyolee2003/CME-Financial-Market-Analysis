"""Read-only raw equality/session/gap QA; original tick probe is never repeated."""
from __future__ import annotations
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo
import hashlib,json,sqlite3
import numpy as np
import pandas as pd

CHICAGO=ZoneInfo('America/Chicago')


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def close_utc(label):
    local=datetime.strptime(str(label),'%Y%m%d%H%M%S')
    a,b=local.replace(tzinfo=CHICAGO,fold=0),local.replace(tzinfo=CHICAGO,fold=1)
    if a.utcoffset()!=b.utcoffset():raise ValueError('DST_AMBIGUOUS_OR_NONEXISTENT')
    stamp=a.astimezone(timezone.utc)
    if stamp.astimezone(CHICAGO).replace(tzinfo=None)!=local:raise ValueError('DST_NONEXISTENT')
    return stamp


def regular_open(close):
    start=close.astimezone(CHICAGO)-timedelta(minutes=1)
    wd,h=start.weekday(),start.hour
    return False if wd==5 else h>=17 if wd==6 else h<16 if wd==4 else h<16 or h>=17


def session_date(stamp):
    local=stamp.astimezone(CHICAGO)-timedelta(minutes=1)
    return (local+timedelta(days=1 if local.hour>=17 else 0)).date().isoformat()


def aggregate(prices,minutes):
    if type(minutes) is not int or minutes not in (1,5,10,15,60):
        raise ValueError('SUPPORTED_COMPLETED_MINUTE_GRID_REQUIRED')
    p=prices.copy();end=pd.to_datetime(p.decision_time_utc,utc=True,format="ISO8601")
    if end.duplicated().any() or not end.is_monotonic_increasing:
        raise ValueError('UNIQUE_SORTED_AGGREGATE_INPUT_REQUIRED')
    # All accepted labels are UTC-minute aligned. A UTC-aligned N-minute grid
    # coincides with Chicago grids for 5/15m; DST folds are rejected upstream.
    p['_bucket']=end.dt.ceil(f'{minutes}min')
    records=[]
    for (segment,bucket),g in p.groupby(['segment_id','_bucket'],sort=True):
        # A segment id supplied by a caller is not a session/contract proof.
        # Defend aggregation independently against boundary mislabelling.
        if g.session_date.nunique()!=1:continue
        if 'contract' in g and g.contract.nunique()!=1:continue
        if len(g)!=minutes:continue
        times=pd.to_datetime(g.decision_time_utc,utc=True,format="ISO8601")
        expected=pd.date_range(bucket-pd.Timedelta(minutes=minutes-1),bucket,freq='min')
        if not np.array_equal(times.astype('int64').to_numpy(),expected.astype('int64').to_numpy()):continue
        records.append({'decision_time_utc':bucket.isoformat(),'segment_id':int(segment),'session_date':g.session_date.iloc[0],
                        'open':float(g.open.iloc[0]),'high':float(g.high.max()),'low':float(g.low.min()),
                        'close':float(g.close.iloc[-1]),'volume':int(g.volume.sum()),'input_bars':minutes,
                        'source_start_utc':times.iloc[0].isoformat(),'feature_available_at_utc':bucket.isoformat(),
                        'execution_permitted':False})
    return pd.DataFrame(records,columns=['decision_time_utc','segment_id','session_date','open','high','low','close','volume','input_bars','source_start_utc','feature_available_at_utc','execution_permitted'])


def qa_prices(db_path,candidate_path,price_only_path,release_manifest):
    source_sha=sha(db_path)
    with sqlite3.connect('file:'+str(Path(db_path).resolve())+'?mode=ro',uri=True) as db:
        integrity=db.execute('pragma integrity_check').fetchone()[0]
        raw=pd.read_sql_query("select * from raw_bars where contract='MNQZ26' and interval_minutes=1 order by local_date,local_time",db)
        conflicts={d+t for d,t in db.execute("select distinct local_date,local_time from bar_revisions where contract='MNQZ26' and interval_minutes=1")}
    if integrity!='ok':raise ValueError('SQLITE_INTEGRITY_FAILED')
    candidate=pd.read_csv(candidate_path,dtype={'local_close_label':str})
    supplied=pd.read_csv(price_only_path,dtype={'local_close_label':str})
    meta=json.loads(Path(release_manifest).read_text(encoding='utf-8-sig'))
    if sha(candidate_path)!=meta['candidate_sha256']:raise ValueError('CANDIDATE_HASH_MISMATCH')
    raw['local_close_label']=raw.local_date+raw.local_time
    raw_map=raw.set_index('local_close_label')
    if candidate.local_close_label.duplicated().any():raise ValueError('DUPLICATE_CANDIDATE_LABEL')
    if not candidate.local_close_label.is_monotonic_increasing:raise ValueError('UNSORTED_CANDIDATE')
    if len(candidate)!=meta['candidate_1m_rows']:raise ValueError('CANDIDATE_ROW_COUNT_MISMATCH')
    p=candidate.copy();p['decision_time_utc']=[close_utc(x).isoformat() for x in p.local_close_label]
    if not (p.decision_time_utc==p.utc_close_candidate).all():raise ValueError('UTC_CONVERSION_MISMATCH')
    mismatch=0
    for r in p.itertuples():
        original=raw_map.loc[r.local_close_label]
        if r.local_close_label in conflicts:raise ValueError('CONFLICT_NOT_QUARANTINED')
        for c,s in [('open','o'),('high','h'),('low','l'),('close','c'),('volume','volume')]:
            mismatch+=Decimal(str(getattr(r,c)))!=Decimal(str(original[s]))
    if mismatch:raise ValueError('RAW_PRICE_VOLUME_MISMATCH')
    values=p[['open','high','low','close','volume']].to_numpy(dtype=float)
    bad=(~np.isfinite(values).all(axis=1))|(p.high<p[['open','close','low']].max(axis=1))|(p.low>p[['open','close','high']].min(axis=1))|(p.volume<0)|(p.volume%1!=0)
    off_tick=((p[['open','high','low','close']]*4).round(8)%1!=0).any(axis=1)
    if bad.any() or off_tick.any():raise ValueError('OHLCV_STRUCTURE_FAILED')
    times=pd.to_datetime(p.decision_time_utc,utc=True,format="ISO8601")
    if not all(regular_open(t.to_pydatetime()) for t in times):raise ValueError('REGULAR_SESSION_TEMPLATE_MISMATCH')
    p['session_date']=[session_date(x.to_pydatetime()) for x in times]
    boundary=times.diff().ne(pd.Timedelta(minutes=1))|p.session_date.ne(p.session_date.shift())
    p['segment_id']=boundary.cumsum().astype(int)-1
    p['segment_start']=boundary
    p['return_1m']=p.close.pct_change(fill_method=None).where(~boundary)
    p['price_received_at_utc']=p.local_close_label.map(raw_map.received_utc)
    unfinished=pd.to_datetime(p.price_received_at_utc,utc=True)<times
    incomplete_labels=p.loc[unfinished,'local_close_label'].tolist()
    p=p.loc[~unfinished].reset_index(drop=True)
    supplied=supplied.loc[~unfinished.to_numpy()].reset_index(drop=True)
    times=pd.to_datetime(p.decision_time_utc,utc=True,format="ISO8601")
    boundary=times.diff().ne(pd.Timedelta(minutes=1))|p.session_date.ne(p.session_date.shift())
    p['segment_id']=boundary.cumsum().astype(int)-1;p['segment_start']=boundary
    p['return_1m']=p.close.pct_change(fill_method=None).where(~boundary)
    p['price_time_status']='CONDITIONAL_CHICAGO_BAR_CLOSE_NOT_LS_CERTIFIED'
    p['price_availability_status']='HISTORICAL_BACKFILL_NOT_HISTORICAL_RECEIPT_REPLAY'
    p['calendar_status']='REGULAR_TEMPLATE_SPECIAL_DATE_ATTESTATION_INCOMPLETE'
    p['research_approved']=False;p['execution_permitted']=False
    raw_labels=set(raw_map.index)
    gaps=[]
    for i in np.flatnonzero(boundary.to_numpy())[1:]:
        a,b=times.iloc[i-1],times.iloc[i];missing=pd.date_range(a+pd.Timedelta(minutes=1),b-pd.Timedelta(minutes=1),freq='min')
        n_open=sum(regular_open(t.to_pydatetime()) for t in missing)
        quarantined=sum(t.astimezone(CHICAGO).strftime('%Y%m%d%H%M%S') in raw_labels for t in missing) if n_open else 0
        gaps.append({'previous_close_utc':a.isoformat(),'next_close_utc':b.isoformat(),'absent_minutes':len(missing),'regular_open_absent':n_open,'observed_in_raw_but_excluded':quarantined,'classification':'OPEN_GAP_OR_QUARANTINE' if n_open else 'REGULAR_MAINTENANCE_OR_WEEKEND'})
    daily=p.groupby('session_date').agg(observed_bars=('close','size'),first=('decision_time_utc','min'),last=('decision_time_utc','max')).reset_index()
    daily['regular_expected_bars']=1380;daily['complete_under_regular_template']=daily.observed_bars.eq(1380)
    complete=set(daily.loc[daily.complete_under_regular_template,'session_date'])
    p['session_complete_under_regular_template']=p.session_date.isin(complete)
    aggregate5,aggregate15=aggregate(p,5),aggregate(p,15)
    checks={}
    if not p.local_close_label.equals(supplied.local_close_label):raise ValueError('SUPPLIED_PRICE_ONLY_ROW_MISMATCH')
    checks['supplied_returns_equal']=bool(np.allclose(p.return_1m,supplied.completed_prev_1m_return,equal_nan=True,atol=1e-12))
    for minutes,agg in [(5,aggregate5),(15,aggregate15)]:
        col=f'completed_{minutes}m_close';mapped=p.decision_time_utc.map(agg.set_index('decision_time_utc').close)
        checks[f'supplied_{minutes}m_closes_equal']=bool(np.allclose(mapped,supplied[col],equal_nan=True))
        volume=p.decision_time_utc.map(agg.set_index('decision_time_utc').volume)
        checks[f'supplied_{minutes}m_volumes_equal']=bool(np.allclose(volume,supplied[f'completed_{minutes}m_volume'],equal_nan=True))
    if not all(checks.values()):raise ValueError('SUPPLIED_DERIVATION_MISMATCH')
    report={'status':'QA_COMPLETED_CONDITIONAL_PROVIDER_CLOCK','raw_rows':len(raw),'input_candidate_rows':len(candidate),'candidate_rows':len(p),'incomplete_bars_quarantined':len(incomplete_labels),'incomplete_labels':incomplete_labels,'raw_equality_mismatches':mismatch,
            'conflicting_timestamps_quarantined':len(conflicts),'ohlcv_errors':int(bad.sum()),'tick_size_errors':int(off_tick.sum()),
            'pre_reference_rows_excluded':int((raw.local_date<'20260914').sum()),'continuity_boundaries':len(gaps),'segments':int(p.segment_id.nunique()),
            'valid_1m_returns':int(p.return_1m.notna().sum()),'complete_5m_bars':len(aggregate5),'complete_15m_bars':len(aggregate15),
            'complete_regular_sessions':len(complete),'raw_sha256':source_sha,'raw_sha256_after_read':sha(db_path),'input_derivation_checks':checks,
            'timezone':'America/Chicago_CONDITIONAL','actual_dst_transition_in_sample':False,'kst_minus_chicago_hours':14,
            'vendor_time_certified':False,'full_special_calendar_attested':False,'continuous_roll_series_created':False,'execution_permitted':False}
    if report['raw_sha256']!=report['raw_sha256_after_read']:raise ValueError('INPUT_MUTATED')
    return p,aggregate5,aggregate15,pd.DataFrame(gaps),daily,report
