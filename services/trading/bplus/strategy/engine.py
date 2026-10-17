"""Atomic, single-writer integrated research decisions and exact FakeBroker.

This is a NEW Work10 policy/ledger, never an edit of Work8 Forward. No account
transport exists. Price/news/model agree or HOLD; there is no weighted vote.
"""
from contextlib import contextmanager,closing
from datetime import datetime,timezone,timedelta
import json
from pathlib import Path
import sqlite3
from threading import RLock
from ...paper import ProcessOwner
from ..broker import BPlusFakeBroker
from ..technical import library_candidates
from ..signals import observe,ConfirmationPolicy
from ..policy import size_contracts
from ..integration.files import parse_bars
from ..integration.runtime import bars_payload
from ..quant.contract import timestamp
from ..validation import content_hash
from . import VERSION
from .models import JSONModel,infer

# Exact existing W1 research confirmation counts; no learner/training import.
CONFIRM={'TREND':2,'BREAKOUT':3,'PULLBACK':2,'MEAN_REVERSION':1}


def utcnow():return datetime.now(timezone.utc)


def combine_candidates(candidates):
    """Unanimous direction and identical protection, not counts/weighted votes."""
    if not candidates:return None,'NO_CONFIRMED_PRICE_SETUP'
    if len({c['side'] for c in candidates})!=1:return None,'PRICE_DIRECTION_CONFLICT'
    if len({(c['stop_points'],c['target_points']) for c in candidates})!=1:return None,'PROTECTION_CONFLICT'
    c=candidates[0]
    return {'side':c['side'],'stop_points':c['stop_points'],'target_points':c['target_points'],
        'families':sorted({c['family'] for c in candidates}),'signal_ids':sorted(c['signal_id'] for c in candidates)},None


def news_context(news,now):
    if not news or news.get('state')!='AVAILABLE':return {'used':False,'state':(news or {}).get('state','MISSING'),'direction':None}
    try:
        events=news['events']
        if not events or any(timestamp(e['available_at'])>now or (now-timestamp(e['available_at'])).total_seconds()>300 for e in events):
            raise ValueError('NEWS_NOT_AVAILABLE')
        if any(timestamp(t)>now for t in news.get('bridge_receipts_utc',[])):raise ValueError('FUTURE_RECEIPT')
        conflict=any(e.get('conflict') for e in events)
        direction=news.get('context_direction')
        return {'used':True,'state':'AVAILABLE','direction':direction if direction in ('LONG','SHORT') else None,'conflict':conflict,
            'evidence_hash':content_hash(news)}
    except (ValueError,TypeError,KeyError):return {'used':False,'state':'INVALID_OR_STALE','direction':None}


class Strategy:
    def __init__(self,path,*,initialize=False,contract='MNQZ26',model_artifact=None,context=(),clock=utcnow):
        self.path=Path(path);self.clock=clock;self.lock=RLock();self.connection=None;self.contract=contract;self.closed=False
        self.model=model_artifact if isinstance(model_artifact,JSONModel) else JSONModel(model_artifact) if model_artifact is not None else None
        self.pins={'version':VERSION,'contract':contract,'model':self.model.version if self.model else None,
            'one_contract':True,'risk_fraction':.001,'time_exit_minutes':15,'mode':'LOCAL_RESEARCH_FAKE_ONLY'}
        if self.path.is_symlink():raise ValueError('REGULAR_STRATEGY_LEDGER_REQUIRED')
        if initialize and self.path.exists():raise FileExistsError('REFUSE_STRATEGY_OVERWRITE')
        if not initialize and not self.path.is_file():raise ValueError('EXISTING_STRATEGY_LEDGER_REQUIRED')
        self.path.parent.mkdir(parents=True,exist_ok=True)
        if self.path.exists():
            with closing(sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                row=db.execute('SELECT pins,seal FROM s10_meta WHERE id=1').fetchone()
                if not row or json.loads(row[0])!=self.pins:raise ValueError('STRATEGY_OR_MODEL_VERSION_REQUIRES_NEW_LEDGER')
                if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)] or row[1]!=self._seal(db):
                    raise ValueError('STRATEGY_LEDGER_INTEGRITY_BLOCKED')
        self.owner=ProcessOwner(str(self.path)+'.owner')
        try:
            now=self.clock()
            if self.path.exists():
                # Acquiring the OS lock proves the previous local writer ended.
                # Expire its local lease before obtaining a fresh broker fence.
                with sqlite3.connect(self.path) as db:db.execute('UPDATE bplus_lease SET expires=? WHERE id=1',(now.isoformat(),))
            self.broker=BPlusFakeBroker(self.path,owner='work10',now=now,lease_seconds=600,
                config={'max_contracts':1,'commission_side':1.,'slippage_ticks_side':1,'margin_per_contract':2000.,
                    'portfolio_risk_fraction':.01,'gap_stress_multiplier':1.5,'soft_buffer_usd':50.})
            self.broker.db=self.transaction
            with self.transaction() as db:
                db.execute('CREATE TABLE IF NOT EXISTS s10_meta(id INTEGER PRIMARY KEY CHECK(id=1),pins TEXT,seal TEXT)')
                db.execute('CREATE TABLE IF NOT EXISTS s10_state(id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT)')
                db.execute('CREATE TABLE IF NOT EXISTS s10_requests(at TEXT PRIMARY KEY,input_hash TEXT,result TEXT,result_hash TEXT)')
                for action in ('UPDATE','DELETE'):
                    db.execute(f"CREATE TRIGGER IF NOT EXISTS s10_requests_{action} BEFORE {action} ON s10_requests BEGIN SELECT RAISE(ABORT,'IMMUTABLE_STRATEGY_DECISION'); END")
                if initialize:
                    history=parse_bars(list(context),contract=contract,asof=now.isoformat()) if context else []
                    s={'history':bars_payload(history),'confirm':{},'phase':'FLAT','exit_pending':None,'last_at':None}
                    db.execute('INSERT INTO s10_state VALUES(1,?)',(json.dumps(s,sort_keys=True),))
                    db.execute('INSERT INTO s10_meta VALUES(1,?,NULL)',(json.dumps(self.pins,sort_keys=True),))
                    db.execute('UPDATE s10_meta SET seal=? WHERE id=1',(self._seal(db),))
                self._check(db)
        except BaseException:
            self.owner.close();raise

    @contextmanager
    def transaction(self):
        with self.lock:
            if self.closed:raise RuntimeError('STRATEGY_OWNER_CLOSED')
            if self.connection is not None:
                yield self.connection;return
            with closing(sqlite3.connect(self.path,timeout=5)) as db:
                db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE');self.connection=db
                try:yield db;db.commit()
                except BaseException:db.rollback();raise
                finally:self.connection=None

    def _seal(self,db):
        tables=('paper_state','paper_orders','paper_fills','paper_events','paper_equity','bplus_fills','bplus_consumed','s10_state')
        existing={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return content_hash({name:db.execute(f'SELECT * FROM {name} ORDER BY rowid').fetchall() for name in tables if name in existing})

    def _check(self,db):
        row=db.execute('SELECT pins,seal FROM s10_meta WHERE id=1').fetchone()
        if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)] or not row or json.loads(row[0])!=self.pins or row[1]!=self._seal(db):
            raise ValueError('STRATEGY_LEDGER_INTEGRITY_BLOCKED')

    def state(self):
        with self.transaction() as db:
            self._check(db);s=json.loads(db.execute('SELECT payload FROM s10_state').fetchone()[0])
            snap=self.broker.snapshot()
            value={'phase':s['phase'],'last_at':s['last_at'],'snapshot':snap,'history_count':len(s['history']),
                'exit_pending':s['exit_pending'],'version':VERSION,'contract':self.contract,'execution_permitted':False}
            return {**value,'state_hash':content_hash(value)}

    def _hold(self,bar,reason):
        s=self.state()
        return {'version':VERSION,'strategy_version':VERSION,'model_version':self.pins['model'],'contract':self.contract,'bar_time':bar.get('close_time'),
            'decision':'HOLD','accepted':False,'reasons':[reason],'risk_blockers':[reason],
            'news_used':False,'model_used':False,'protection':None,'state':s,'state_hash':s['state_hash'],
            'approved_models':0,'approved_strategies':0,'execution_permitted':False}

    def step(self,completed_bar,news_snapshot=None,model_artifact=None,state=None,*,external_features=None):
        now=self.clock();body=dict(completed_bar);received=body.get('received_at');raw={k:body.get(k) for k in ('close_time','open','high','low','close','volume')}
        with self.lock:
            try:
                if body.get('contract')!=self.contract or body.get('complete') is not True:raise ValueError('CONTRACT_OR_INCOMPLETE_BAR')
                bar=parse_bars([raw],contract=self.contract,asof=now.isoformat())[0]
                if not bar.close_time<=timestamp(received)<=now or (now-bar.close_time).total_seconds()>60:raise ValueError('PRICE_AVAILABILITY_WINDOW')
            except (ValueError,TypeError,KeyError):return self._hold(body,'INVALID_OR_UNAVAILABLE_PRICE')
            artifact=model_artifact if model_artifact is not None else self.model
            try:
                model=artifact if isinstance(artifact,JSONModel) else JSONModel(artifact) if artifact is not None else None
                if (model.version if model else None)!=self.pins['model']:return self._hold(body,'MODEL_REPLACEMENT_REQUIRES_NEW_LEDGER')
            except (ValueError,TypeError,KeyError,OSError):model=None
            fingerprint=content_hash({'bar':body,'news':news_snapshot,'model':self.pins['model'],'external':external_features})
            with self.transaction() as db:
                self._check(db)
                old=db.execute('SELECT input_hash,result,result_hash FROM s10_requests WHERE at=?',(bar.close_time.isoformat(),)).fetchone()
                if old:
                    result=json.loads(old[1])
                    if content_hash(result)!=old[2]:raise ValueError('STRATEGY_RESULT_CORRUPT')
                    return result if old[0]==fingerprint else self._hold(body,'SAME_BAR_INPUT_CONFLICT_NO_REDECISION')
                current=self.state()
                if state is not None and state.get('state_hash')!=current['state_hash']:return self._hold(body,'STATE_CONFLICT')
                s=json.loads(db.execute('SELECT payload FROM s10_state').fetchone()[0])
                if s['last_at'] and bar.close_time<=timestamp(s['last_at']):return self._hold(body,'REVERSED_BAR')
                b=self.broker
                lease=db.execute('SELECT expires FROM bplus_lease WHERE id=1').fetchone()[0]
                if timestamp(lease)<=now:b.fence=b.acquire(now)
                else:b.renew(now)
                history=parse_bars(s['history'],contract=self.contract,asof=now.isoformat()) if s['history'] else []
                gap=bool(history and bar.close_time-history[-1].close_time!=timedelta(minutes=5))
                if gap:history=[];s['confirm']={}
                history.append(bar)
                transitions=[];before=b.snapshot();open_time=bar.close_time-timedelta(minutes=5)
                if s['exit_pending'] and open_time>=timestamp(s['exit_pending']['available_at']):
                    b._protect(db,bar.open,bar.open,bar.open,open_time)
                    pos=b.get(db,'position')
                    if pos:
                        for lot in list(pos['lots']):b._close_lot(db,pos,lot,bar.open,'RESEARCH_TIME_EXIT',open_time)
                    s['exit_pending']=None;transitions.append('EXIT_PENDING_TO_FLAT')
                b.on_bar(bar)
                snap=b.snapshot();pos=snap['position']
                if pos and any(now-timestamp(l['entry_at_utc'])>=timedelta(minutes=15) for l in pos['lots']):
                    s['exit_pending']={'available_at':now.isoformat(),'reason':'15M_TIME_EXIT_AT_NEXT_ELIGIBLE_OPEN'}
                    transitions.append('HOLDING_TO_EXIT_PENDING')
                candidates=library_candidates(history);confirmed=[];reasons=[]
                if len(history)<35:reasons.append('PRICE_WARMUP')
                if len({c['side'] for c in candidates})>1:s['confirm']={};reasons.append('PRICE_DIRECTION_CONFLICT')
                else:
                    for c in candidates:
                        key=c['family'];prior=s['confirm'].get(key)
                        if prior and prior.get('side')!=c['side']:prior=None
                        setup=prior['setup_id'] if prior else 's10-'+content_hash({'family':key,'side':c['side'],'at':bar.close_time.isoformat(),'level':c['level']})
                        level=prior['level'] if prior else c['level']
                        confirmation=observe(prior,bar,level,c['side'],c['atr'],ConfirmationPolicy('work10.'+key,CONFIRM[key]),setup,
                            available_at_utc=received,decision_time_utc=now)
                        if confirmation['status']=='CONFIRMED':
                            confirmed.append({**c,'setup_id':setup,'signal_id':confirmation['signal_id']});s['confirm'].pop(key,None)
                        elif confirmation['status']=='CONFIRMING':s['confirm'][key]=confirmation
                        else:s['confirm'].pop(key,None)
                selected,reason=combine_candidates(confirmed)
                if reason:reasons.append(reason)
                news=news_context(news_snapshot,now)
                prediction=infer(model,history,contract=self.contract,decision_at=now.isoformat(),received_at=received,external=external_features)
                if selected and news['used'] and (news.get('conflict') or news['direction'] not in (None,selected['side'])):
                    reasons.append('NEWS_PRICE_CONFLICT');selected=None
                if selected and prediction['used']:
                    f=prediction['forecast'];direction='LONG' if f['raw_return_prediction']>0 else 'SHORT' if f['raw_return_prediction']<0 else 'HOLD'
                    if f['out_of_distribution'] or direction!=selected['side']:
                        reasons.append('MODEL_OOD_OR_PRICE_CONFLICT');selected=None
                # A still-unfilled request may be canceled using CURRENT
                # context; already elapsed fills are never canceled retroactively.
                pending_veto=False
                for order in b.snapshot()['working_orders']:
                    opposite_price=any(c['side']!=order['side'] for c in candidates)
                    opposite_news=news['used'] and (news.get('conflict') or news['direction'] not in (None,order['side']))
                    opposite_model=False
                    if prediction['used']:
                        f=prediction['forecast'];sign='LONG' if f['raw_return_prediction']>0 else 'SHORT' if f['raw_return_prediction']<0 else 'HOLD'
                        opposite_model=f['out_of_distribution'] or sign!=order['side']
                    if order['status'] in ('ACKNOWLEDGED','PARTIAL') and (opposite_price or opposite_news or opposite_model):
                        b.cancel(order['signal_id'],now=now);pending_veto=True
                if pending_veto:
                    reasons.append('PENDING_CONTEXT_CONFLICT_CANCELED');selected=None
                blockers=[]
                snap=b.snapshot();pos=snap['position']
                if not snap['reconciled']:blockers.append('POSITION_OR_ORDER_UNCERTAIN')
                if snap['account_risk']['state'] not in ('NORMAL','REDUCED') or snap['state']['halted']:blockers.append('LOSS_OR_HALT_LIMIT')
                if snap['working_orders']:blockers.append('ENTRY_PENDING_OR_UNKNOWN')
                if pos:blockers.append('POSITION_ALREADY_HELD')
                if s['exit_pending']:blockers.append('EXIT_PENDING')
                closed_now=len(snap['fills'])>len(before['fills']) and any(f['kind']=='EXIT' for f in snap['fills'][len(before['fills']):])
                if closed_now:blockers.append('SAME_BAR_EXIT_NO_REENTRY')
                # Explicit NEW scoped research reanalysis; never production C+ approval.
                after=snap['cplus_required_after']
                if after and now>timestamp(after) and len(history)>=35 and selected and not blockers:
                    b.set(db,'cplus_required_after',None);b.set(db,'cplus_snapshot_hash',content_hash({'price':bars_payload(history),'news':news,'model':prediction}))
                    b.event(db,'WORK10_SCOPED_RESEARCH_REANALYSIS',{'scope':'PRICE_OPTIONAL_NEWS_MODEL_NOT_PRODUCTION_CPLUS'},now)
                if b.get(db,'cplus_required_after'):blockers.append('POST_EXIT_REANALYSIS_PENDING')
                decision='HOLD';protection=None;order_status=None
                if selected and not blockers:
                    p={**selected,'contract':self.contract,'entry_reference':bar.close,'strategy_id':'WORK10_DIRECTION_CONSENSUS',
                        'version':VERSION,'setup_id':'setup-'+content_hash([c['setup_id'] for c in confirmed]),
                        'signal_id':'signal-'+content_hash(selected['signal_ids'])}
                    size=size_contracts(b.params(db,snap['equity_usd'],.001,p['stop_points'],p['target_points']))
                    if size['quantity']>=1:
                        order_status=b.submit_bplus(p,1,now,.001)
                        if order_status=='ACKNOWLEDGED':decision=p['side'];transitions.append('FLAT_TO_ENTRY_PENDING')
                        else:blockers.append('FAKE_SUBMISSION_'+order_status)
                    else:blockers+=size['blockers'] or ['ONE_CONTRACT_OVER_RISK_BUDGET']
                    protection={'stop_points':p['stop_points'],'target_points':p['target_points'],'time_exit_minutes':15,'quantity':1}
                snap=b.snapshot()
                s.update(history=bars_payload(history),last_at=bar.close_time.isoformat(),
                    phase='EXIT_PENDING' if s['exit_pending'] else 'HOLDING' if snap['position'] else 'ENTRY_PENDING' if snap['working_orders'] else 'FLAT')
                db.execute('UPDATE s10_state SET payload=? WHERE id=1',(json.dumps(s,sort_keys=True,allow_nan=False),))
                db.execute('UPDATE s10_meta SET seal=? WHERE id=1',(self._seal(db),))
                public=self.state()
                result={'version':VERSION,'strategy_version':VERSION,'model_version':prediction['model_version'],'contract':self.contract,'bar_time':bar.close_time.isoformat(),
                    'signal_bar_time':bar.close_time.isoformat(),'signal_generated_at':now.isoformat(),
                    'data_received_at':received,'available_at':now.isoformat(),'decision_at':now.isoformat(),
                    'decision':decision,'accepted':True,'signal':selected,'reasons':sorted(set(reasons or ['COHERENT_RESEARCH_SETUP'])),
                    'news_used':news['used'],'news':news,'model_used':prediction['used'],'model':prediction,
                    'risk_blockers':sorted(set(blockers)),'protection':protection,'fake_order_status':order_status,
                    'transitions':transitions,'gap_reset':gap,'state':public,'state_hash':public['state_hash'],
                    'approved_models':0,'approved_strategies':0,'performance_approved':False,'execution_permitted':False}
                db.execute('INSERT INTO s10_requests VALUES(?,?,?,?)',(bar.close_time.isoformat(),fingerprint,json.dumps(result,sort_keys=True,allow_nan=False),content_hash(result)))
                return result

    def close(self):
        with self.lock:
            self.closed=True;self.owner.close()
