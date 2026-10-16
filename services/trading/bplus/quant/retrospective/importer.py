"""Read immutable MNQ staging, retain all accessible history with explicit quality.

No LS transport, synthetic candles, original mutation, or NQ_CONTINUOUS alias.
"""
from pathlib import Path
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import sqlite3,hashlib,json
import pandas as pd
import numpy as np
from services.axis2_stage1.market_qa import close_utc,session_date,regular_open,aggregate
from ...validation import content_hash


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def read_sqlite(path,*,contract='MNQZ26',roll_reference='2026-09-14'):
    p=Path(path).resolve();before=sha(p)
    with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('SQLITE_INTEGRITY_FAILED')
        raw=pd.read_sql_query('SELECT * FROM raw_bars WHERE contract=? AND interval_minutes=1 ORDER BY local_date,local_time',db,params=(contract,))
        rev=pd.read_sql_query('SELECT * FROM bar_revisions WHERE contract=? AND interval_minutes=1 ORDER BY local_date,local_time',db,params=(contract,))
    if raw.empty:raise ValueError('NO_REQUESTED_CONTRACT_ROWS')
    conflicts=set(rev.local_date+rev.local_time);accepted=[];quarantine=[]
    for r in raw.to_dict('records'):
        label=r['local_date']+r['local_time'];reason=[]
        try:
            t=close_utc(label);received=datetime.fromisoformat(r['received_utc'].replace('Z','+00:00'))
            if received.tzinfo is None:raise ValueError('UNKNOWN_RECEIPT_ZONE')
            vals=[float(r[k]) for k in ('o','h','l','c','volume')];o,h,l,c,v=vals
            if not all(np.isfinite(vals)) or not 0<l<=min(o,c)<=max(o,c)<=h or v<0 or int(v)!=v:reason.append('INVALID_OHLCV')
            if any(abs(x*4-round(x*4))>1e-7 for x in (o,h,l,c)):reason.append('OFF_TICK')
            if received<t:reason.append('UNFINISHED_WHEN_FIRST_COLLECTED')
        except (ValueError,TypeError,OverflowError):reason.append('UNKNOWN_TIME_OR_NUMERIC');t=None
        if label in conflicts:reason.append('QUARANTINED_REVISION_CONFLICT')
        if reason:quarantine.append({'local_label':label,'reasons':reason,'record_hash':content_hash(r)});continue
        local=t.astimezone(ZoneInfo('America/Chicago'));start=local-timedelta(minutes=1)
        special=start.date().isoformat()=='2026-09-07' and 12<=start.hour<17
        status='REGULAR_TEMPLATE_MATCH' if regular_open(t) and not special else 'SPECIAL_OR_CLOSED_TEMPLATE'
        accepted.append({'decision_time_utc':t.isoformat(),'observation_time':t.isoformat(),'published_at':None,
                         'received_at':r['received_utc'],'available_at':t.isoformat(),'revision':'FIRST_SEEN_UNCONFLICTED',
                         'source':'LS_O3103_ARCHIVE','source_hash':before,'contract':contract,'open':o,'high':h,'low':l,'close':c,'volume':int(v),
                         'session_date':session_date(t),'local_label':label,'calendar_status':status,
                         'liquidity_partition':'THIN_PRE_REFERENCE' if local.date().isoformat()<roll_reference else 'POST_REFERENCE',
                         'availability_basis':'BACKFILL_CLOSE_TIME_HYPOTHESIS_NOT_HISTORICAL_RECEIPT',
                         'price_time_status':'CONDITIONAL_CHICAGO_CLOSE_LABEL_NOT_CERTIFIED','status':'RETROSPECTIVE_NOT_PIT_VERIFIED'})
    frame=pd.DataFrame(accepted)
    if frame.empty:raise ValueError('NO_ACCEPTED_RESEARCH_ROWS')
    stamps=pd.to_datetime(frame.decision_time_utc,utc=True)
    boundary=stamps.diff().ne(pd.Timedelta(minutes=1))|frame.session_date.ne(frame.session_date.shift())|frame.liquidity_partition.ne(frame.liquidity_partition.shift())
    frame['segment_id']=boundary.cumsum().astype(int)-1
    sessions=frame.groupby('session_date').agg(observed_bars=('close','size'),first=('decision_time_utc','min'),last=('decision_time_utc','max')).reset_index()
    clean=sessions.loc[(sessions.observed_bars==1380)&(sessions.session_date>='2026-09-15')&(sessions.session_date<='2026-10-14'),'session_date'].tolist()
    after=sha(p)
    if after!=before:raise ValueError('IMMUTABLE_SOURCE_CHANGED')
    frames={}
    for minutes in (5,15):
        agg=aggregate(frame,minutes)
        meta=frame.set_index('decision_time_utc')
        for col in ('received_at','source','source_hash','contract','price_time_status','calendar_status','liquidity_partition','availability_basis','revision','status'):
            agg[col]=agg.decision_time_utc.map(meta[col])
        # Receipt for an aggregate is the latest actual backfill receipt of its components.
        receipt_frame=frame[['segment_id','decision_time_utc','received_at']].copy()
        receipt_frame['_bucket']=pd.to_datetime(receipt_frame.decision_time_utc,utc=True).dt.ceil(f'{minutes}min')
        receipt_frame['_receipt']=pd.to_datetime(receipt_frame.received_at,utc=True)
        receipts=receipt_frame.groupby(['segment_id','_bucket'])._receipt.max()
        agg['received_at']=[receipts.loc[(r.segment_id,pd.Timestamp(r.decision_time_utc))].isoformat() for r in agg.itertuples()]
        agg['observation_time']=agg.decision_time_utc;agg['published_at']=None;agg['available_at']=agg.decision_time_utc
        agg['clean21']=agg.session_date.isin(clean);frames[minutes]=agg
    info={'scope':'EXPLORATORY_RETROSPECTIVE','input_file':p.name,'input_sha256':before,'input_sha256_after_read':after,
          'raw_rows':len(raw),'accepted_1m':len(frame),'revision_variants':len(rev),'conflicting_timestamps':len(conflicts),
          'quarantine_count':len(quarantine),'quarantine_reasons':pd.Series([reason for q in quarantine for reason in q['reasons']]).value_counts().to_dict(),
          'complete_5m':len(frames[5]),'complete_15m':len(frames[15]),'segments':int(frame.segment_id.nunique()),
          'clean21_sessions':clean,'clean21_1m':int(frame.session_date.isin(clean).sum()),'clean21_5m':int(frames[5].clean21.sum()),'clean21_15m':int(frames[15].clean21.sum()),
          'liquidity_partitions':frame.liquidity_partition.value_counts().to_dict(),'special_or_closed_observations':int((frame.calendar_status!='REGULAR_TEMPLATE_MATCH').sum()),
          'price_clock_certified':False,'historical_receipt_replay':False,'continuous_nq_created':False,'research_approved':False,'exploratory_use_authorized':True,'execution_permitted':False}
    return frame,frames,sessions,quarantine,info
