"""One local durable W1 coordinator around the existing locked B+ engine.

Q = SYNTHETIC_QA and R = RETROSPECTIVE/SEALED_FORWARD never share a ledger.
SQLite fencing is a shared-file single-writer guard, not a distributed lease.
No account, network, secret, registry promotion, or external execution transport.
"""
from datetime import timedelta
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
import json
import sqlite3
import time
from threading import RLock
from .contracts import envelope, validate_envelope, timestamp, ROLES
from ..policy import finite
from ..broker import BPlusFakeBroker
from ..engine import BPlusEngine
from ..validation import content_hash
from ...core import Bar


def _fatal_sqlite_owner(method):
    """A failed ledger owner cannot automatically retry an uncertain mutation."""
    def guarded(self,*args,**kwargs):
        if getattr(self,'_fatal_ledger_error',False):raise RuntimeError('W1_FATAL_LEDGER_OWNER_NO_AUTOMATIC_RETRY')
        try:return method(self,*args,**kwargs)
        except sqlite3.DatabaseError:
            self._fatal_ledger_error=True
            raise
    return guarded


class W1Runtime:
    def __init__(self, path, *, role, owner, now, registry=(), contract='MNQZ26',
                 risk_fraction=.001, lease_seconds=30, starting_equity=100000., config=None):
        if role not in ROLES: raise ValueError('W1_ROLE_ISOLATION')
        self.path=Path(path); self.role=role; self.contract=contract; self._phase_lock=RLock()
        # Check identity BEFORE acquiring a new owner/fence or mutating old DB.
        if self.path.exists():
            try:
                with closing(sqlite3.connect(f'file:{self.path}?mode=ro',uri=True)) as db:
                    if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
                        raise sqlite3.DatabaseError('QUICK_CHECK_FAILED')
                    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    if 'w1_identity' not in tables:raise ValueError('W1_DEDICATED_ROLE_DATABASE_REQUIRED')
                    old=db.execute('SELECT role,contract FROM w1_identity WHERE id=1').fetchone()
                    if old!=(role,contract):raise ValueError('W1_ROLE_OR_CONTRACT_DATABASE_ISOLATION')
            except sqlite3.DatabaseError as exc:
                raise RuntimeError('W1_LEDGER_INTEGRITY_BLOCKED_NO_REPAIR') from exc
        if role!='SYNTHETIC_QA' and any(r.get('release_status')=='APPROVED' for r in registry):
            raise ValueError('W1_REAL_APPROVALS_NOT_AVAILABLE')
        if role=='SYNTHETIC_QA' and any(r.get('approval_scope')!='SYNTHETIC_QA_ONLY' for r in registry):
            raise ValueError('W1_QA_REGISTRY_SCOPE')
        self.broker=BPlusFakeBroker(self.path,starting_equity,owner=owner,now=timestamp(now) if isinstance(now,str) else now,
                                   lease_seconds=lease_seconds,config=config)
        with self.broker.db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS w1_identity(id INTEGER PRIMARY KEY CHECK(id=1),role TEXT,contract TEXT);
            CREATE TABLE IF NOT EXISTS w1_inputs(identity TEXT PRIMARY KEY,input_hash TEXT,payload TEXT,status TEXT,protection_done INTEGER,result TEXT);
            CREATE TABLE IF NOT EXISTS w1_minutes(close_at TEXT PRIMARY KEY,payload TEXT,source_hash TEXT,metadata TEXT);
            CREATE TABLE IF NOT EXISTS w1_clock(id INTEGER PRIMARY KEY CHECK(id=1),decision_at TEXT);
            CREATE TABLE IF NOT EXISTS w1_bar_identity(interval INTEGER,close_at TEXT,bar_hash TEXT,metadata TEXT,PRIMARY KEY(interval,close_at));
            CREATE TABLE IF NOT EXISTS w1_queue(identity TEXT PRIMARY KEY,priority INTEGER,payload TEXT,status TEXT);
            CREATE TABLE IF NOT EXISTS w1_audit(seq INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT,payload TEXT);
            CREATE TRIGGER IF NOT EXISTS w1_identity_immutable_update BEFORE UPDATE ON w1_identity BEGIN SELECT RAISE(ABORT,'IMMUTABLE_W1_ROLE'); END;
            CREATE TRIGGER IF NOT EXISTS w1_identity_immutable_delete BEFORE DELETE ON w1_identity BEGIN SELECT RAISE(ABORT,'IMMUTABLE_W1_ROLE'); END;
            ''')
            db.execute('INSERT OR IGNORE INTO w1_identity VALUES(1,?,?)',(role,contract))
        self.engine=BPlusEngine(self.broker,registry,fixture=role=='SYNTHETIC_QA',risk_fraction=risk_fraction)

    def _audit(self,db,kind,payload):
        db.execute('INSERT INTO w1_audit(kind,payload) VALUES(?,?)',(kind,json.dumps(payload,sort_keys=True,allow_nan=False)))

    def heartbeat(self, now):
        now=timestamp(now) if isinstance(now,str) else now
        with self._phase_lock:self._heartbeat(now)

    def _heartbeat(self,now):
        with self.broker.db() as db:
            row=db.execute('SELECT decision_at FROM w1_clock WHERE id=1').fetchone()
            if row and now<timestamp(row[0]):raise ValueError('W1_MONOTONIC_OWNER_CLOCK')
        self.broker.renew(now)
        with self.broker.db() as db:
            self.broker.check_fence(db,now)
            db.execute('INSERT OR REPLACE INTO w1_clock VALUES(1,?)',(now.isoformat(),))
            self._audit(db,'OWNER_HEARTBEAT',{'owner':self.broker.owner,'fence':self.broker.fence,'at':now.isoformat()})

    @staticmethod
    def _bar(payload):
        end=payload.get('bar_close_time_utc',payload.get('close_time_utc'))
        prices=[payload[k] for k in ('open','high','low','close')];volume=payload.get('volume',0)
        if not finite(*prices,volume) or volume<0 or int(volume)!=volume:raise ValueError('W1_FINITE_INTEGER_VOLUME_REQUIRED')
        if any(abs(x/.25-round(x/.25))>1e-8 for x in prices):raise ValueError('W1_ACTUAL_CONTRACT_OFF_TICK')
        return Bar(timestamp(end),*(payload[k] for k in ('open','high','low','close')),payload.get('volume',0))

    def _aggregate(self, bar, source_hash, payload, source_id):
        b=self.broker
        with b.db() as db:
            key=bar.close_time.isoformat();raw=json.dumps(asdict(bar),default=lambda v:v.isoformat(),sort_keys=True)
            metadata=json.dumps({'session_id':payload.get('session_id'),'segment_id':payload.get('segment_id'),'source_id':source_id},sort_keys=True)
            old=db.execute('SELECT payload,source_hash,metadata FROM w1_minutes WHERE close_at=?',(key,)).fetchone()
            if old and old!=(raw,source_hash,metadata):raise ValueError('W1_MINUTE_REVISION_CONFLICT')
            latest=db.execute('SELECT max(close_at) FROM w1_minutes').fetchone()[0]
            if not old and latest and timestamp(key)<timestamp(latest):raise ValueError('W1_LATE_MINUTE_QUARANTINED')
            db.execute('INSERT OR IGNORE INTO w1_minutes VALUES(?,?,?,?)',(key,raw,source_hash,metadata))
            if bar.close_time.minute%5:return None
            wanted=[(bar.close_time-timedelta(minutes=i)).isoformat() for i in range(4,-1,-1)]
            rows=[db.execute('SELECT payload,source_hash,metadata FROM w1_minutes WHERE close_at=?',(t,)).fetchone() for t in wanted]
            if any(r is None for r in rows):
                self._audit(db,'FIVE_MINUTE_GAP_BLOCKED',{'close':key});return None
            if len({(r[1],r[2]) for r in rows})!=1 or (self.role!='SYNTHETIC_QA' and payload.get('session_id') is None):
                self._audit(db,'FIVE_MINUTE_SESSION_SEGMENT_SOURCE_BOUNDARY',{'close':key});return None
            bars=[json.loads(r[0]) for r in rows]
            return Bar(bar.close_time,bars[0]['open'],max(r['high'] for r in bars),min(r['low'] for r in bars),bars[-1]['close'],sum(r['volume'] for r in bars))

    def _bar_identity(self,bar,interval,event,now):
        metadata=json.dumps({k:event['payload'].get(k) for k in ('session_id','segment_id','revision')},sort_keys=True)
        digest=content_hash({'bar':{**asdict(bar),'close_time':bar.close_time.isoformat()},'source_id':event['source_id'],'source_hash':event['source_hash']})
        with self.broker.db() as db:
            self.broker.check_fence(db,now)
            old=db.execute('SELECT bar_hash,metadata FROM w1_bar_identity WHERE interval=? AND close_at=?',(interval,bar.close_time.isoformat())).fetchone()
            if old and old!=(digest,metadata):raise ValueError('W1_BAR_REVISION_CONFLICT')
            latest=db.execute('SELECT max(close_at) FROM w1_bar_identity WHERE interval=?',(interval,)).fetchone()[0]
            if not old and latest and bar.close_time<timestamp(latest):raise ValueError('W1_LATE_BAR_QUARANTINED')
            db.execute('INSERT OR IGNORE INTO w1_bar_identity VALUES(?,?,?,?)',(interval,bar.close_time.isoformat(),digest,metadata))

    def enqueue(self,event):
        """Durable local ingress. Known protective events outrank bar decisions."""
        validate_envelope(event,kind='MarketEvent',role=self.role)
        if event['contract']!=self.contract:raise ValueError('W1_CONTRACT_ROLLOVER_REQUIRES_NEW_RUN')
        now=timestamp(event['decision_time_utc'])
        # Ingress does not advance the processed decision clock: batching t1,t2
        # must not make the still-pending t1 event look retroactively late.
        with self.broker.db() as db:
            clock=db.execute('SELECT decision_at FROM w1_clock WHERE id=1').fetchone()
        self.broker.renew(max(now,timestamp(clock[0])) if clock else now)
        eid=event.get('identity') or event['envelope_hash'];raw=json.dumps(event,sort_keys=True)
        kind=event['payload'].get('kind',event['payload'].get('event_type','BAR'))
        priority=0 if kind in ('TICK','KILL','RECONCILE') else 1 if kind=='HEARTBEAT' else 2
        with self.broker.db() as db:
            self.broker.check_fence(db,now)
            old=db.execute('SELECT payload FROM w1_queue WHERE identity=?',(eid,)).fetchone()
            if old and old[0]!=raw:raise ValueError('W1_QUEUE_ID_CONFLICT')
            db.execute('INSERT OR IGNORE INTO w1_queue VALUES(?,?,?,?)',(eid,priority,raw,'PENDING'))
        return eid

    def drain(self,**context):
        """Drain already-enqueued equal-time events by protection priority.

        Across times chronological ordering is retained. Payload receipt clocks
        are never rewritten to turn retrospective data into live observations.
        """
        with self.broker.db() as db:
            rows=[(i,p,json.loads(e)) for i,p,e in db.execute("SELECT identity,priority,payload FROM w1_queue WHERE status='PENDING'")]
        rows.sort(key=lambda r:(timestamp(r[2]['decision_time_utc']),r[1],r[0]))
        result=[]
        for identity,_,event in rows:
            try:outcome=self.process(event,**context)
            except (ValueError,TypeError,KeyError) as exc:
                # A malformed ingress record must not starve a later valid
                # protective tick. Fencing failures remain fatal to this owner.
                with self.broker.db() as db:
                    self.broker.check_fence(db,timestamp(event['decision_time_utc']))
                    db.execute("UPDATE w1_queue SET status='QUARANTINED' WHERE identity=?",(identity,))
                    self._audit(db,'QUEUE_INPUT_QUARANTINED',{'identity':identity,'reason':str(exc)})
                result.append({'quarantined':True,'identity':identity,'reason':str(exc),'execution_permitted':False})
                continue
            with self.broker.db() as db:
                self.broker.check_fence(db,timestamp(event['decision_time_utc']))
                db.execute("UPDATE w1_queue SET status='DONE' WHERE identity=?",(identity,))
            result.append(outcome)
        return result

    def _forecast_inputs(self, forecast, candidates, now):
        """Return accepted research payloads or fail closed. Never modifies approval."""
        envelopes=[]
        if forecast is not None:
            if isinstance(forecast,dict) and forecast.get('kind')=='ModelForecast':envelopes=[forecast]
            elif isinstance(forecast,dict) and isinstance(forecast.get('envelopes'),list):envelopes=forecast['envelopes']
            elif isinstance(forecast,(list,tuple)):envelopes=list(forecast)
            else:raise ValueError('W1_FORECAST_ENVELOPE_REQUIRED')
        hashes=set()
        for e in envelopes:
            validate_envelope(e,kind='ModelForecast',role=self.role)
            age=(now-timestamp(e['decision_time_utc'])).total_seconds()
            if age<0 or age>45:raise ValueError('W1_STALE_MODEL_FORECAST')
            hashes.add(e['payload']['feature_vector_hash'])
        result=[]
        for item in candidates:
            if isinstance(item,dict) and item.get('kind')=='StrategyCandidate':
                validate_envelope(item,kind='StrategyCandidate',role=self.role);item=item['payload']
            if not isinstance(item,dict) or item.get('release_status')!='RESEARCH':raise ValueError('W1_EXTERNAL_CANDIDATE_RESEARCH_ONLY')
            at=item.get('decision_time_utc')
            if at and not 0<=(now-timestamp(at)).total_seconds()<=45:raise ValueError('W1_STALE_STRATEGY_CANDIDATE')
            if hashes and item.get('feature_vector_hash') not in hashes:raise ValueError('W1_CANDIDATE_FEATURE_LINEAGE')
            result.append(json.loads(json.dumps(item,allow_nan=False)))
        return result

    def _strategy_phase(self,now,five,blocks,accepted,frames,layers,bridge,regime,event_reaction,early_exit_event,fill_limit,behavior):
        # The slow learner callback holds no lock. Only this short broker/engine
        # phase and protective mutations serialize within one Runtime object.
        with self._phase_lock:
            b=self.broker
            with b.db() as db:latest=db.execute('SELECT decision_at FROM w1_clock WHERE id=1').fetchone()
            superseded=bool(latest and timestamp(latest[0])>now)
            if superseded:blocks.append('DECISION_SUPERSEDED_BY_NEWER_EVENT')
            if five is None:return None
            if (now-five.close_time).total_seconds()>45:blocks.append('FIVE_MINUTE_DECISION_DEADLINE_MISSED')
            if not blocks:
                return self.engine.cycle(now,frames or {},layers or {},bridge,regime=regime,
                    event_reaction=event_reaction,early_exit_event=early_exit_event,
                    fill_bar=five,fill_limit=fill_limit,behavior=behavior,research_candidates=accepted)
            if not superseded:b.on_bar(five,fill_limit=fill_limit)
            return None

    @_fatal_sqlite_owner
    def process(self,event,*,frames=None,layers=None,bridge=None,regime='TREND',forecast=None,
                forecasts=None,candidates=(),candidate=None,behavior='ACKNOWLEDGED',fill_limit=None,
                early_exit_event=None,event_reaction='UNCERTAIN',analysis_factory=None):
        started=time.perf_counter();validate_envelope(event,kind='MarketEvent',role=self.role)
        if event['contract']!=self.contract:raise ValueError('W1_CONTRACT_ROLLOVER_REQUIRES_NEW_RUN')
        now=timestamp(event['decision_time_utc']);b=self.broker
        # Every path, including duplicate/error/heartbeat, checks the current fence.
        eid=event.get('identity') or event['envelope_hash'];digest=event['envelope_hash']
        with b.db() as db:
            old=db.execute('SELECT input_hash,status,protection_done,result FROM w1_inputs WHERE identity=?',(eid,)).fetchone()
            clock=db.execute('SELECT decision_at FROM w1_clock WHERE id=1').fetchone()
            check_at=max(now,timestamp(clock[0])) if clock else now
            b.check_fence(db,check_at)
            if old and old[0]!=digest:raise ValueError('W1_EVENT_ID_PAYLOAD_CONFLICT')
            if old and old[1]=='DONE':return json.loads(old[3])
        self.heartbeat(now)
        with b.db() as db:
            if not old:db.execute('INSERT INTO w1_inputs VALUES(?,?,?,?,?,?)',(eid,digest,json.dumps(event,sort_keys=True),'PENDING',0,None))
        p=event['payload'];kind=p.get('kind',p.get('event_type','BAR'));bar=None;five=None
        previous_seq=max([e['seq'] for e in b.snapshot()['events']],default=0)
        # Highest-priority hard protection/reconciliation commits BEFORE any ML
        # decoding, strategy data checks or expensive technical calculation.
        if not old or not old[2]:
            if kind=='TICK':
                if not finite(p['price']) or p['price']<=0 or abs(p['price']/.25-round(p['price']/.25))>1e-8:raise ValueError('W1_ACTUAL_CONTRACT_OFF_TICK')
                with self._phase_lock:b.on_tick(p['price'],now)
            elif kind=='BAR':
                if p.get('completed') is not True:raise ValueError('W1_UNFINISHED_BAR')
                bar=self._bar(p)
                interval=p.get('interval_minutes',1 if p.get('interval','1m')=='1m' else 5)
                if interval not in (1,5):raise ValueError('W1_INPUT_INTERVAL')
                if bar.close_time>now or bar.close_time.second or bar.close_time.microsecond:raise ValueError('W1_BAR_TIME')
                self._bar_identity(bar,interval,event,now)
                if interval==1:five=self._aggregate(bar,event['source_hash'],p,event['source_id'])
                else:
                    if bar.close_time.minute%5:raise ValueError('W1_FIVE_MINUTE_GRID')
                    five=bar
                with self._phase_lock:b.protect_bar(bar,now)
            elif kind=='KILL':
                with self._phase_lock:b.halt('W1_QA_OR_LOCAL_KILL',now=now)
            elif kind not in ('HEARTBEAT','RECONCILE','NEWS','MACRO'):raise ValueError('W1_EVENT_KIND')
            if early_exit_event and kind in ('TICK','BAR'):
                with self._phase_lock:b.approved_early_exit(early_exit_event,p['price'] if kind=='TICK' else bar.close,now)
            with b.db() as db:
                b.check_fence(db,now);self._audit(db,'PROTECTION_AND_RECONCILIATION_FIRST',{'identity':eid,'reconciled':b.reconcile_db(db)})
                db.execute('UPDATE w1_inputs SET protection_done=1 WHERE identity=?',(eid,))
        elif kind=='BAR':
            bar=self._bar(p)
            interval=p.get('interval_minutes',1)
            five=self._aggregate(bar,event['source_hash'],p,event['source_id']) if interval==1 else bar
        decision=None;blocks=[];accepted=[];analysis_seconds=0.
        try:
            if analysis_factory is not None:
                analysis_started=time.perf_counter()
                analyzed=analysis_factory()
                analysis_seconds=time.perf_counter()-analysis_started
                if not isinstance(analyzed,dict):raise ValueError('W1_ANALYSIS_RESULT_OBJECT_REQUIRED')
                forecast=analyzed.get('forecasts',analyzed.get('forecast'))
                candidates=analyzed.get('candidates',())
                if analysis_seconds>45:raise ValueError('W1_MODEL_COMPUTATION_DEADLINE_MISSED')
            accepted=self._forecast_inputs(forecast if forecast is not None else forecasts,list(candidates)+([candidate] if candidate is not None else []),now)
        except sqlite3.DatabaseError:
            # Ledger integrity errors are fatal to this owner, never a model
            # fallback that could continue an already-pending entry/fill path.
            raise
        except Exception as exc:
            blocks.append('MODEL_INPUT_BLOCKED:'+str(exc))
        decision=self._strategy_phase(now,five,blocks,accepted,frames,layers,bridge,regime,event_reaction,early_exit_event,fill_limit,behavior)
        snap=b.snapshot();fills=[f for f in snap['fills'] if f.get('execution_id')]
        # A concurrent newer protective event owns its own receipt/decision
        # envelope. Do not relabel that event with this older analysis clock.
        new_events=[e for e in snap['events'] if e['seq']>previous_seq and timestamp(e['at_utc'])<=now]
        payload={'decision':decision,'blockers':blocks,'account_risk':snap['account_risk'],
                 'position_quantity':snap['position']['quantity'] if snap['position'] else 0,
                 'reconciled':snap['reconciled'],'candidate_count':len(accepted),'mode':'FAKE_PAPER',
                 'role':self.role,'execution_permitted':False,'independent_stage1_approval':False}
        risk=envelope('RiskDecision',payload,role=self.role,contract=self.contract,decision_time_utc=now.isoformat(),source_id='w1.runtime',source_hash=digest,
                      available_at_utc=event.get('available_at_utc'),received_at_utc=event.get('received_at_utc'),identity=eid)
        execution_envelopes=[envelope('ExecutionEvent',{'broker_event':e,'scope':'SYNTHETIC_QA_ONLY' if self.role=='SYNTHETIC_QA' else 'RESEARCH_ONLY','execution_permitted':False},
            role=self.role,contract=self.contract,decision_time_utc=now.isoformat(),source_id='w1.fakebroker',source_hash=digest,
            available_at_utc=event.get('available_at_utc'),received_at_utc=event.get('received_at_utc'),identity=str(e['seq'])) for e in new_events]
        result={'risk_decision':risk,'decision':decision,'execution_events':new_events,'fills_count':len(fills),
                'execution_event_envelopes':execution_envelopes,
                'protection_priority':True,'model_candidates_received':len(accepted),'execution_permitted':False,
                'timing':{'processing_seconds':time.perf_counter()-started,'decision_deadline_seconds':45,
                          'analysis_seconds':analysis_seconds,
                          'archive_arrival_latency_known':self.role=='SEALED_FORWARD'}}
        with b.db() as db:
            b.check_fence(db,now);self._audit(db,'EVENT_COMPLETED',{'identity':eid,'candidate_count':len(accepted),'blockers':blocks})
            db.execute('UPDATE w1_inputs SET status=?,result=? WHERE identity=?',('DONE',json.dumps(result,sort_keys=True,allow_nan=False),eid))
        return result

    def status(self):
        snap=self.broker.snapshot()
        with self.broker.db() as db:
            counts=dict(db.execute('SELECT status,count(*) FROM w1_inputs GROUP BY status'))
        return {'role':self.role,'contract':self.contract,'counts':counts,'snapshot':snap,
                'lease_scope':'SHARED_SQLITE_ONLY_NOT_DISTRIBUTED','execution_permitted':False}
