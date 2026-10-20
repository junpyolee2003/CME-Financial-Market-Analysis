"""Separate, immutable o3103 chart-minute intake for Work15 research features.

Not an OVC observation source or broker-order permission. Timestamps are
Chicago END *hypotheses*; no clock/provider/roll attestation is claimed.
"""
from __future__ import annotations
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from pathlib import Path
import hashlib,json,os,sqlite3
from services.trading.ls_mnq_history import normalize_rows
from services.trading.bplus.evidence.clock_alignment import hypothesis_close

DEFAULT_CHART_DB=Path(__file__).resolve().parents[4]/'data/runtime/competition2026/work15_o3103_chart_source.sqlite'

def stage_chart_page(rows,contract,received_at,*,path=DEFAULT_CHART_DB):
    if contract!='MNQZ26':raise ValueError('CHART_CONTRACT_UNAUTHORIZED')
    if received_at.tzinfo is None:raise ValueError('CHART_RECEIPT_CLOCK_REQUIRED')
    receipt=received_at.astimezone(timezone.utc)
    normalized=normalize_rows([{'date':r['local_date'],'time':r['local_time'],
                                **{k:r[k] for k in ('open','high','low','close','volume')}} for r in rows])
    admitted=[]
    for r in normalized:
        at=hypothesis_close(r['local_date']+r['local_time'],zone='America/Chicago',bar_label='END')
        age=(receipt-at).total_seconds()
        # Never stage a future/current/incomplete candle. Keep age bounded
        # here; older historical data remains in the separate history archive.
        # Hold back the newest 180s: o3103 may revise just-closed bars.\n        # Existing first-seen research rows remain immutable and untrusted.\n        if not 180<=age<=720:continue
        payload={'contract':contract,'source':'LS_DEMO_O3103_CHART_RESEARCH',
                 'start_at':(at-timedelta(minutes=1)).isoformat(),
                 'end_at':at.isoformat(),'received_at':receipt.isoformat(),
                 'provider_label':r['local_date']+r['local_time'],
                 'clock_policy':'CHICAGO_END_HYPOTHESIS',
                 'provider_clock_verified':False,'roll_verified':False,
                 'execution_permitted':False,
                 **{k:r[k] for k in ('open','high','low','close','volume')}}
        body=json.dumps(payload,sort_keys=True,separators=(',',':'))
        admitted.append((contract+':'+at.isoformat(),hashlib.sha256(body.encode()).hexdigest(),body))
    if not admitted:return {'status':'NO_COMPLETED_CHART_CANDLES','accepted':0,'execution_permitted':False}
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with sqlite3.connect(path,timeout=10) as db:
        os.chmod(path,0o600)
        db.execute('CREATE TABLE IF NOT EXISTS chart_minute (id TEXT PRIMARY KEY, digest TEXT NOT NULL, payload TEXT NOT NULL)')
        count=0;conflict=0
        for key,digest,body in admitted:
            previous=db.execute('SELECT payload FROM chart_minute WHERE id=?',(key,)).fetchone()
            if previous:
                # New snapshots can have later receipt times. Compare source
                # OHLCV, not the observation receipt; never overwrite.
                prior=json.loads(previous[0]);new=json.loads(body)
                if any(Decimal(str(prior[k]))!=Decimal(str(new[k])) for k in ('open','high','low','close','volume')):
                    conflict+=1
                continue
            db.execute('INSERT INTO chart_minute VALUES (?,?,?)',(key,digest,body));count+=1
    return {'status':'CHART_RESEARCH_STAGED','accepted':count,'conflicts':conflict,
            'clock_attested':False,'execution_permitted':False}
