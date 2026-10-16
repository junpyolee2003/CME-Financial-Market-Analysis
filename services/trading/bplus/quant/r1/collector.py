"""File/stream-only MNQ receipt collector. No network, credentials or order imports.

First local receipt is measured here, never copied from provider history. Input
producer must be independently authorized; configuration is not certification.
"""
import json,sqlite3,uuid,math,time
from pathlib import Path
from datetime import datetime,timezone,timedelta
from urllib.parse import urlsplit
import pandas as pd
from .sessions import SessionCalendar
from .signatures import verify_record
from ..core_ml.forward import ForwardLedger
from ..core_ml.portable import core_digest
from ..contract import timestamp,DICTIONARY
from ..retrospective.features import indicator_frame
from ..retrospective import VERSION

ALLOWED={'source_id','contract','bar_close_time_utc','provider_published_at','producer_received_at','open','high','low','close','volume','revision','complete','interval_minutes','signature_hex'}
def clock():return datetime.now(timezone.utc)

class Collector:
    def __init__(self,out,models,source,calendar,*,now=None):
        fields={'source_id','source_url','license_reference','evidence_sha256','fixture','rights_reviewed','max_lag_seconds','producer_public_key_hex'}
        if not set(source)<=fields:raise ValueError('SOURCE_CONFIGURATION_FIELDS_NO_CREDENTIALS')
        identity_url=urlsplit(source.get('source_url',''))
        if identity_url.username or identity_url.password or identity_url.query:raise ValueError('SOURCE_IDENTITY_URL_NO_CREDENTIALS_OR_QUERY')
        self.out=Path(out);self.out.mkdir(parents=True,exist_ok=True);self.path=self.out/'capture.sqlite3';self.owner=str(uuid.uuid4());self.models=models;self.source=source;self.calendar=SessionCalendar(calendar)
        self.bound={'version':'r1.forward.plan.v1','models':{h:b['model_hash'] for h,b in models.items()},'source':source,'calendar_hash':self.calendar.hash,
            'feature_versions':{h:b['feature_version'] for h,b in models.items()},'preprocessing_hashes':{h:core_digest(b['transform']) for h,b in models.items()},
            'cost_assumptions':{h:{k:b['config'][k] for k in ('commission_side_usd','slippage_ticks_side')} for h,b in models.items()},
            'roll_policy':'FIXED_MNQZ26_NEW_CONTRACT_REQUIRES_NEW_FROZEN_RUN','risk_policy':'NO_ORDERS_INDEPENDENT_RISKGATE_UNCHANGED',
            'contract':'MNQZ26','target_clock':'BAR_CLOSE_TO_CLOSE_WITH_MEASURED_DECISION_DELAY','outcome_not_before_decision_plus_horizon':True,
            'research_approved':False,'registry_approved':False,'execution_permitted':False}
        now=now or clock()
        if set(models)!={'5','15','60'} or any(b['horizon_minutes']!=int(h) for h,b in models.items()):raise ValueError('THREE_FROZEN_HORIZONS_REQUIRED')
        self.ledgers={h:ForwardLedger(self.out/('forward_'+h+'.sqlite3')) for h in models}
        with self.db() as db:
            db.executescript('CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT);'
                'CREATE TABLE IF NOT EXISTS lease(id INTEGER PRIMARY KEY CHECK(id=1),owner TEXT,expires TEXT);'
                'CREATE TABLE IF NOT EXISTS raw(id INTEGER PRIMARY KEY,bar_key TEXT,body_hash TEXT UNIQUE,payload TEXT,received TEXT,status TEXT,segment INTEGER);'
                'CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,at TEXT,kind TEXT,payload TEXT,previous_hash TEXT,event_hash TEXT);'
                'CREATE TABLE IF NOT EXISTS rejected_outcomes(at TEXT,horizon INTEGER,reason TEXT,PRIMARY KEY(at,horizon));')
            row=db.execute('SELECT payload FROM config').fetchone()
            if row and json.loads(row[0])!=self.bound:raise ValueError('FROZEN_SOURCE_MODEL_OR_CALENDAR_CHANGED')
            if not row:
                for h,b in models.items():
                    with sqlite3.connect(self.ledgers[h].path) as frozen_db:existing=frozen_db.execute('SELECT plan,model FROM freeze').fetchone()
                    if existing and existing!=(core_digest(self.bound),core_digest(b)):raise ValueError('PARTIAL_FREEZE_MISMATCH')
                    if not existing:self.ledgers[h].freeze(b,self.bound,clock=now)
                db.execute('INSERT INTO config VALUES(1,?)',(json.dumps(self.bound,sort_keys=True),))
                self.event(db,now,'FREEZE',{'plan_hash':core_digest(self.bound),'actual_provider_verified':False})
        with self.db() as db:
            for table in ('raw','events','config'):
                for action in ('UPDATE','DELETE'):
                    db.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'IMMUTABLE_AUDIT'); END")
        self.acquire(now)
    def db(self):return sqlite3.connect(self.path,timeout=5)
    def event(self,db,now,kind,payload):
        last=db.execute('SELECT event_hash FROM events ORDER BY id DESC LIMIT 1').fetchone();prev=last[0] if last else '0'*64
        body={'at':now.isoformat(),'kind':kind,'payload':payload,'previous_hash':prev};db.execute('INSERT INTO events(at,kind,payload,previous_hash,event_hash) VALUES(?,?,?,?,?)',(now.isoformat(),kind,json.dumps(payload,sort_keys=True),prev,core_digest(body)))
    def acquire(self,now):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT owner,expires FROM lease').fetchone()
            if old and old[0]!=self.owner and timestamp(old[1])>now:raise ValueError('ANOTHER_DATA_ONLY_WRITER_ACTIVE')
            db.execute('INSERT OR REPLACE INTO lease VALUES(1,?,?)',(self.owner,(now+timedelta(seconds=30)).isoformat()))
    def stop(self,*,now=None):
        now=now or clock()
        with self.db() as db:
            db.execute('DELETE FROM lease WHERE owner=?',(self.owner,));self.event(db,now,'STOP',{'background_worker_installed':False})
    def source_allowed(self):
        s=self.source;u=urlsplit(s.get('source_url',''))
        blocked=any(v in (u.hostname or '').lower() for v in ('ls-sec','ebest','xing','lsfinance')) or any(v in u.path.lower() for v in ('account','order','balance','position','cancel','amend'))
        identified=s.get('fixture') is True or (len(s.get('producer_public_key_hex',''))==64 and all(c in '0123456789abcdefABCDEF' for c in s['producer_public_key_hex']))
        return bool(identified and s.get('rights_reviewed') is True and s.get('license_reference') and len(s.get('evidence_sha256',''))==64 and all(c in '0123456789abcdefABCDEF' for c in s['evidence_sha256']) and s.get('source_id') and u.scheme=='https' and u.hostname and not u.username and not u.password and not u.query and not blocked)
    def observe(self,payload,*,now=None):
        now=now or clock();self.acquire(now)
        if not set(payload)<=ALLOWED:raise ValueError('SOURCE_RECORD_SCHEMA_FIELDS')
        if not self.source_allowed():raise ValueError('NO_AUTHORIZED_MARKET_DATA_ONLY_SOURCE')
        authenticated=verify_record(self.source,payload)
        close=timestamp(payload['bar_close_time_utc']);pub=payload.get('provider_published_at');r=dict(payload);r['received_at']=now.isoformat();r['first_seen_at']=now.isoformat()
        r['bar_close_time_utc']=close.isoformat()
        for field in ('provider_published_at','producer_received_at'):
            if r.get(field):r[field]=timestamp(r[field]).isoformat()
        key=payload.get('source_id','')+':'+payload.get('contract','')+':'+close.isoformat();hashbody={k:v for k,v in r.items() if k not in ('producer_received_at','received_at','first_seen_at','signature_hex')};bh=core_digest(hashbody)
        reason=None;sess=self.calendar.at(close)
        if payload.get('source_id')!=self.source['source_id']:reason='UNIDENTIFIED_SOURCE'
        elif payload.get('contract')!='MNQZ26':reason='UNKNOWN_OR_ROLLED_CONTRACT'
        elif payload.get('complete') is not True or payload.get('interval_minutes')!=1:reason='INCOMPLETE_OR_NONMINUTE_BAR'
        elif close.second or close.microsecond or close>now:reason='FUTURE_OR_UNALIGNED_CLOSE'
        elif pub and not close<=timestamp(pub)<=now:reason='PUBLISH_CLOCK_ERROR'
        elif payload.get('producer_received_at') and timestamp(payload['producer_received_at'])>now:reason='RECEIVER_CLOCK_IN_FUTURE'
        elif (now-close).total_seconds()>self.source.get('max_lag_seconds',30):reason='STALE_OR_BACKFILL_NOT_LIVE'
        elif sess is None:reason='UNKNOWN_SESSION_OR_SPECIAL_CLOSURE'
        elif payload.get('revision',0)!=0:reason='CORRECTION_NOT_ORIGINAL'
        values=[payload.get(k) for k in ('open','high','low','close','volume')]
        if not all(type(v) in (int,float) and math.isfinite(v) for v in values) or min(values[:4])<=0 or values[-1]<0:reason='INVALID_OHLCV'
        elif payload['high']<max(payload['open'],payload['low'],payload['close']) or payload['low']>min(payload['open'],payload['high'],payload['close']) or any(abs(v*4-round(v*4))>1e-8 for v in values[:4]) or payload['volume']%1:reason='OHLCV_OR_TICK_ERROR'
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM raw WHERE body_hash=?',(bh,)).fetchone():self.event(db,now,'DUPLICATE',{'hash':bh});return 'DUPLICATE'
            revisions=db.execute('SELECT 1 FROM raw WHERE bar_key=?',(key,)).fetchone()
            last=db.execute("SELECT payload,segment FROM raw WHERE status='ACCEPTED' ORDER BY id DESC LIMIT 1").fetchone();segment=0
            if revisions:reason='QUARANTINED_REVISION_CONFLICT'
            if last:
                prev=json.loads(last[0]);segment=last[1]
                if close<=timestamp(prev['bar_close_time_utc']) and not revisions:reason='NONMONOTONE_OR_LATE'
                prior_session=self.calendar.at(prev['bar_close_time_utc'])
                if close-timestamp(prev['bar_close_time_utc'])!=timedelta(minutes=1) or sess!=prior_session:segment+=1
            r.update(producer_signature_verified=authenticated,source_hash=bh,session_date=sess['session_date'] if sess else None,segment_id=segment)
            db.execute('INSERT INTO raw(bar_key,body_hash,payload,received,status,segment) VALUES(?,?,?,?,?,?)',(key,bh,json.dumps(r,sort_keys=True),now.isoformat(),reason or 'ACCEPTED',segment))
            self.event(db,now,reason or 'ACCEPTED',{'hash':bh,'bar_close':close.isoformat(),'received':now.isoformat()})
        if reason:return reason
        if close.minute%5==0:self.predict(now,segment)
        self.mature(now)
        return 'ACCEPTED'
    def accepted(self):
        with self.db() as db:return [json.loads(p) for p, in db.execute("SELECT payload FROM raw WHERE status='ACCEPTED' ORDER BY id")]
    def snapshot(self,now,segment):
        raw=[r for r in self.accepted() if r['segment_id']==segment];frames={}
        for minutes in (5,15):
            buckets={}
            for r in raw:
                t=timestamp(r['bar_close_time_utc']);end=t+timedelta(minutes=(-t.minute)%minutes);buckets.setdefault(end,[]).append(r)
            bars=[]
            for end,rs in sorted(buckets.items()):
                if len(rs)!=minutes or timestamp(rs[-1]['bar_close_time_utc'])!=end:continue
                bars.append({'decision_time_utc':end.isoformat(),'segment_id':segment,'open':rs[0]['open'],'high':max(r['high'] for r in rs),'low':min(r['low'] for r in rs),
                    'close':rs[-1]['close'],'volume':sum(r['volume'] for r in rs),'received_at':max(r['received_at'] for r in rs),'published_at':max((r['provider_published_at'] for r in rs if r.get('provider_published_at')),default=None),
                    'source_hash':core_digest([r['source_hash'] for r in rs])})
            frames[minutes]=indicator_frame(pd.DataFrame(bars),str(minutes)+'m') if bars else pd.DataFrame()
        if len(frames[5])<35:return None
        last=frames[5].iloc[-1]
        # Any correction in the feature history prevents a fresh forecast.
        with self.db() as db:
            corrected=[json.loads(p) for p, in db.execute("SELECT payload FROM raw WHERE status LIKE '%REVISION%' OR status LIKE '%CORRECTION%'")]
        if any(timestamp(raw[0]['bar_close_time_utc'])<=timestamp(r['bar_close_time_utc'])<=timestamp(last.decision_time_utc) for r in corrected):return None
        values={n:None for n in DICTIONARY};provenance={}
        for minutes,frame in frames.items():
            if frame.empty:continue
            latest=frame.iloc[-1];lineage=core_digest(frame.source_hash.tolist())
            for name in (n for n in frame.columns if n.startswith(str(minutes)+'m.')):
                v=latest[name]
                if pd.isna(v) or not math.isfinite(v):continue
                values[name]=float(v);provenance[name]={'observation_time':latest.decision_time_utc,'available_at':latest.received_at,'received_at':latest.received_at,
                    'published_at':latest.published_at,'source':self.source['source_id'],'source_hash':lineage,'transform_version':'mnq.segment.technical.v1',
                    'availability_basis':'MEASURED_RECEIPT','role':'RETROSPECTIVE_NOT_PIT_VERIFIED','status':'LIVE_MEASURED_RESEARCH_NOT_RELEASED','contract':'MNQZ26','segment':segment}
        f={'version':VERSION,'scope':'EXPLORATORY_RETROSPECTIVE','decision_time_utc':now.isoformat(),'bar_close_time_utc':last.decision_time_utc,
            'mnq_contract':'MNQZ26','decision_price':float(last.close),'values':values,'missing_mask':{n:v is None for n,v in values.items()},'provenance':provenance,
            'dataset_role':'SEALED_FORWARD','execution_permitted':False,'all_requested_features_pit_verified':False}
        f['feature_vector_hash']=core_digest(f);return f
    def predict(self,now,segment):
        f=self.snapshot(now,segment)
        if not f:
            with self.db() as db:self.event(db,now,'NO_PREDICTION_INSUFFICIENT_OR_CORRECTED_HISTORY',{})
            return
        for h,b in self.models.items():
            try:self.ledgers[h].record(b,f,clock=now)
            except sqlite3.IntegrityError:pass # already preregistered, preserve first receipt
    def mature(self,now):
        raw=self.accepted();lookup={r['bar_close_time_utc']:r for r in raw}
        with self.db() as db:bad=[json.loads(p) for p, in db.execute("SELECT payload FROM raw WHERE status LIKE '%REVISION%' OR status LIKE '%CORRECTION%'")]
        for h,ledger in self.ledgers.items():
            with sqlite3.connect(ledger.path) as db:pending=list(db.execute('SELECT at,payload FROM snapshots WHERE at NOT IN (SELECT at FROM horizon_outcomes WHERE horizon=?)',(int(h),)))
            for at,body in pending:
                f=json.loads(body);start=timestamp(f['bar_close_time_utc']);end=start+timedelta(minutes=int(h));b=lookup.get(end.isoformat())
                if not b or now<timestamp(at)+timedelta(minutes=int(h)):continue
                path=[lookup.get((start+timedelta(minutes=k)).isoformat()) for k in range(1,int(h)+1)];entry=lookup.get(start.isoformat())
                invalid=not entry or any(x is None or x['segment_id']!=entry['segment_id'] for x in path) or any(start<=timestamp(x['bar_close_time_utc'])<=end for x in bad)
                if invalid:
                    with self.db() as db:db.execute('INSERT OR IGNORE INTO rejected_outcomes VALUES(?,?,?)',(at,int(h),'GAP_SESSION_ROLL_OR_CORRECTION'))
                    continue
                price=f['decision_price'];label={'label_start_utc':start.isoformat(),'label_end_utc':end.isoformat(),'available_at_utc':max(r['received_at'] for r in path),
                    'contract':'MNQZ26','entry_price':price,'return':b['close']/price-1,'execution_return':b['close']/price-1,
                    'adverse_long':max(0,1-min(r['low'] for r in path)/price),'adverse_short':max(0,max(r['high'] for r in path)/price-1),
                    'scope':'SEALED_FORWARD_BAR_CLOSE_TO_CLOSE_NOT_EXECUTION','dataset_role':'SEALED_FORWARD'}
                ledger.outcome_horizon({'decision_time_utc':at,'labels':{h:label}},h,clock=now)
    def verify_audit(self):
        previous='0'*64
        with self.db() as db:
            for at,kind,payload,prev,hash_ in db.execute('SELECT at,kind,payload,previous_hash,event_hash FROM events ORDER BY id'):
                if prev!=previous or core_digest({'at':at,'kind':kind,'payload':json.loads(payload),'previous_hash':prev})!=hash_:raise ValueError('AUDIT_CHAIN_MISMATCH')
                previous=hash_
        return previous
    def status(self):
        with self.db() as db:
            records=list(db.execute('SELECT payload,status FROM raw'));events=db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
            rejects=db.execute('SELECT COUNT(*) FROM rejected_outcomes').fetchone()[0]
        rows=[json.loads(p) for p,s in records if s=='ACCEPTED'];lags=sorted((timestamp(r['received_at'])-timestamp(r['bar_close_time_utc'])).total_seconds() for r in rows)
        fixture=self.source.get('fixture') is True;counts={h:l.status() for h,l in self.ledgers.items()}
        return {'version':'r1.forward.status.v1','status':'FIXTURE_ONLY' if fixture else 'CAPTURING_RESEARCH' if self.source_allowed() else 'LIVE_DATA_BLOCKED_NO_AUTHORIZED_SOURCE',
            'forward_live_received_rows':0 if fixture else len(rows),'fixture_received_rows':len(rows) if fixture else 0,
            'forward_predictions_preregistered':0 if fixture else sum(x['predictions'] for x in counts.values()),
            'matured_future_outcomes':0 if fixture else sum(x['matured_horizon_outcomes'] for x in counts.values()),'per_horizon':counts,
            'provider_verified':False,'producer_signatures_verified':bool(rows) and all(r.get('producer_signature_verified') for r in rows),'source_configuration_reviewed':self.source_allowed(),'raw_records':len(records),'audit_events':events,'rejected_outcomes':rejects,
            'data_age_distribution_seconds':{'min':min(lags),'max':max(lags),'median':lags[len(lags)//2]} if lags else None,
            'first_received_utc':rows[0]['received_at'] if rows else None,'last_received_utc':rows[-1]['received_at'] if rows else None,
            'audit_chain_tip':self.verify_audit(),'hosted_background_worker_installed':False,'research_approved':False,'registry_approved':False,'execution_permitted':False}
