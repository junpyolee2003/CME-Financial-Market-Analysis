"""Read-only historical MNQ warmup bridge eligibility audit.

Explores explicit provider clock hypotheses without attesting any of them.
Staging data MUST NOT be inserted into live Work15 observations by this tool.
"""
from __future__ import annotations
from datetime import datetime
import json,sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
from services.trading.ls_mnq_history import DEFAULT_ARCHIVE

def audit_warmup(path=DEFAULT_ARCHIVE, *, contract='MNQZ26', live_db=None):
    path=Path(path)
    report=dict(contract=contract,execution_permitted=False,history_certified=False,
                automatic_live_promotion=False,clock_policy='UNATTESTED_CANDIDATE_ONLY')
    if not path.is_file():
        return dict(report,status='BLOCKED',blockers=['HISTORY_STAGING_NOT_FOUND'])
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
        rows=db.execute("""SELECT local_date,local_time,o,h,l,c,volume
                FROM raw_bars WHERE contract=? AND interval_minutes=1
                ORDER BY local_date,local_time""",(contract,)).fetchall()
        conflicts=db.execute("""SELECT COUNT(*) FROM bar_revisions
                WHERE contract=? AND interval_minutes=1""",(contract,)).fetchone()[0]
    if not rows:
        return dict(report,status='BLOCKED',blockers=['NO_STAGED_MNQ_BARS'])
    labels=[datetime.strptime(r[0]+r[1],'%Y%m%d%H%M%S') for r in rows]
    overlaps=[]
    if live_db:
        d=Path(live_db)
        if d.is_file() and d.name.startswith('work15_'):
            with sqlite3.connect(d.resolve().as_uri()+'?mode=ro',uri=True) as db:
                events=db.execute("SELECT payload FROM entries WHERE key LIKE 'obs:%'").fetchall()
            live={pd.Timestamp(b['start_at']).isoformat():b for (raw,) in events
                  if (b:=json.loads(raw)).get('kind')=='bar'
                  and b.get('contract')==contract}
        else:live={}
    else:live={}
    candidates=[]
    for zone in ('America/Chicago','America/New_York','UTC'):
        tz=ZoneInfo(zone);converted=[];ambiguous=0
        for t in labels:
            dt=t.replace(tzinfo=tz)
            if dt.replace(fold=1).utcoffset()!=dt.utcoffset():
                ambiguous+=1
            converted.append(pd.Timestamp(dt).tz_convert('UTC'))
        ix=pd.DatetimeIndex(converted)
        delta=ix.to_series().diff().dt.total_seconds().fillna(0)
        segments=(delta!=60).cumsum()
        length=int(segments.groupby(segments).size().max()) if len(ix) else 0
        # Candidate historical labels may refer to bar END, not START.
        overlap_by_policy={}
        for policy in ('START','END'):
            hits=0;matched=0
            for tick,r in zip(ix,rows):
                start=tick if policy=='START' else tick-pd.Timedelta(minutes=1)
                actual=live.get(start.isoformat())
                if actual is None:continue
                hits+=1
                if all(float(actual[k])==float(value) for k,value in zip(
                    ('open','high','low','close','volume'),r[2:])):
                    matched+=1
            overlap_by_policy[policy]={'overlaps':hits,'exact_ohlcv_matches':matched}
        # CME Globex regular equity-index session: Sunday 17:00 through
        # Friday 16:00 Chicago local; daily 16:00-17:00 maintenance.
        # This checks the plausibility of provider label hypotheses only.
        # A provider bar labeled END may legitimately equal 16:00 at close.
        session_by_label={}
        for policy in ('START','END'):
            offsets=pd.Timedelta(minutes=1) if policy=='END' else pd.Timedelta(0)
            candidate_starts=ix-offsets
            local=candidate_starts.tz_convert('America/Chicago')
            weekday=local.dayofweek
            minute=local.hour*60+local.minute
            regular=((weekday==6)&(minute>=17*60))|((weekday>=0)&(weekday<=3)&((minute<16*60)|(minute>=17*60)))|((weekday==4)&(minute<16*60))
            outside=int((~regular).sum())
            session_by_label[policy]=dict(
                regular_session_minutes=int(regular.sum()),
                outside_regular_session_minutes=outside,
                regular_session_fraction=round(float(regular.mean()),6),
                cme_regular_session_compatible=(outside==0))
        candidates.append(dict(timezone_hypothesis=zone,distinct_local_dates=len({x.date() for x in labels}),
                               longest_contiguous_minutes=length,ambiguous_dst_labels=ambiguous,
                               overlap_by_label_policy=overlap_by_policy,session_by_label_policy=session_by_label,verified=False))
    report.update(status='HISTORICAL_WARMUP_REVIEW_REQUIRED',
                  historical_bars=len(rows),historical_revisions=conflicts,
                  earliest_local=labels[0].isoformat(),latest_local=labels[-1].isoformat(),
                  hypotheses=candidates,
                  blockers=['OFFICIAL_PROVIDER_TIMEZONE_AND_BAR_LABEL_NOT_ATTESTED',
                            'TRADING_SESSION_AND_ROLL_NOT_VERIFIED',
                            'STAGED_HISTORY_MUST_NOT_AUTO_ENTER_EXECUTION_FEATURES'])
    return report

def main():
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--archive',default=str(DEFAULT_ARCHIVE))
    p.add_argument('--live-db')
    args=p.parse_args()
    print(json.dumps(audit_warmup(args.archive,live_db=args.live_db),indent=2,ensure_ascii=False))

if __name__=='__main__':main()
