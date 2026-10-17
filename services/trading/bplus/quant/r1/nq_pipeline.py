"""Offline vendor NQ chain -> sessions/frames/indicators/paired diagnostics.

Supplied manifests permit engineering validation, never independent certification.
"""
import argparse,json,csv,hashlib
from pathlib import Path
from datetime import timedelta
import pandas as pd
from .sessions import SessionCalendar,session_bars,daily_ma200,audit_rolls
from ..core_ml.nq_import import load_nq,aggregate,paired_asof
from ..contract import timestamp
from ..retrospective.features import indicator_frame

def run(path,manifest,calendar,roll,mnq=()):
    rows,info=load_nq(path,manifest)
    if roll.get('policy_id')!=manifest['roll_policy_id']:raise ValueError('ROLL_POLICY_ID_MISMATCH')
    cal=SessionCalendar(calendar);rollcheck=audit_rolls(rows,roll)
    for r in rows:
        if cal.at(r['close_time_utc']) is None:raise ValueError('NQ_OUTSIDE_VERIFIED_SESSION')
    daily=session_bars(rows,cal);weekly=session_bars(rows,cal,'1w');frames={str(m)+'m':aggregate(rows,m) for m in (5,10,15,60)}
    frames.update({'1d':daily,'1w':weekly});tables={}
    for name,rs in frames.items():
        if not rs:tables[name]=pd.DataFrame();continue
        records=[];segment=0;previous=None
        for r in rs:
            if previous and (r['underlying_contract']!=previous['underlying_contract'] or (name.endswith('m') and timestamp(r['close_time_utc'])-timestamp(previous['close_time_utc'])!=timedelta(minutes=int(name[:-1])))):segment+=1
            # close_time is an observation label, not proof of availability.
            # Retrospective indicator rows must never masquerade as online
            # model inputs when collected after the candle closed.
            records.append({**r,'segment_id':segment,
                'decision_time_utc':r['close_time_utc'],
                'research_scope':'RETROSPECTIVE_NQ_NOT_PIT_APPROVED',
                'first_usable_at_utc':r['available_at'],
                'pit_usable_at_close':timestamp(r['available_at'])<=timestamp(r['close_time_utc'])});previous=r
        frame=pd.DataFrame(records)
        for c in ('open','high','low','close','volume'):frame[c]=frame[c].astype(float)
        tables[name]=indicator_frame(frame,'nq.'+name)
    pairs=[];lookup={r['close_time_utc']:r for r in mnq}
    for r in rows:
        m=lookup.get(r['close_time_utc'])
        if not m:continue
        # Genuine historical backfill may align observations but cannot pretend
        # to have arrived before a past 5m forecast outcome.
        decision=max(timestamp(r['available_at']),timestamp(m['available_at']))
        try:
            basis=paired_asof(r,m,decision.isoformat(),max_age_seconds=60)
            pairs.append({'at':r['close_time_utc'],**basis,'received_decision_at':decision.isoformat()})
        except ValueError:continue
    late_source_rows=sum(timestamp(r['available_at'])>timestamp(r['close_time_utc']) for r in rows)
    status={**info,'intraday_rows':{k:len(v) for k,v in frames.items()},'daily_ma200':daily_ma200(daily),
        'late_at_close_source_rows':late_source_rows,
        'historical_indicator_scope':'RETROSPECTIVE_NQ_NOT_PIT_APPROVED',
        'online_nq_feature_promotion_approved':False,
        'calendar_hash':cal.hash,'roll_audit':rollcheck,'paired_measured_asof_rows':len(pairs),'paired_values':pairs,
        'nq_incremental_ml':'REQUIRES_INDEPENDENT_SOURCE_TIME_REVIEW_NOT_AUTO_APPROVED',
        'backadjustment_pit_warning':'LATEST_BACKADJUSTED_HISTORY_WITHOUT_ASOF_VINTAGES_IS_NOT_PIT_SAFE',
        'same_expiry_basis_is_futures_curve_carry':False,'execution_permitted':False}
    return tables,status

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--csv',required=True);p.add_argument('--manifest',required=True);p.add_argument('--calendar',required=True);p.add_argument('--roll',required=True);p.add_argument('--mnq-csv');p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    if a.out.exists():raise ValueError('NEW_OUTPUT_DIRECTORY_REQUIRED')
    def read(s):return json.loads(Path(s).read_text())
    mnq=list(csv.DictReader(open(a.mnq_csv))) if a.mnq_csv else []
    tables,status=run(a.csv,read(a.manifest),read(a.calendar),read(a.roll),mnq);a.out.mkdir(parents=True)
    for name,t in tables.items():t.to_csv(a.out/('nq_'+name+'.csv'),index=False)
    (a.out/'status.json').write_text(json.dumps(status,indent=2)+'\n');print(json.dumps(status))
