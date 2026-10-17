"""Durable, deterministic FAKE broker. No broker credentials or network imports.

Exactly one integral MNQ contract; sub-contract partial fills are impossible.
Acknowledged-unfilled and uncertain outcomes are modeled without retransmission.
"""
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import os
try:
    import fcntl
except ImportError:  # Windows local sidecar; never pretend flock is available.
    fcntl = None
import json
from math import ceil, floor, isfinite
from pathlib import Path
import sqlite3
from .core import Bar, RiskPolicy, Signal
from .data import CONTRACT, utc, session_id
from .ledger import OrderLedger

class ProcessOwner:
    """Single writer on one shared local/POSIX volume. Not a distributed lease."""
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        self.file=open(path,'a+b')
        try:
            if fcntl is not None:
                fcntl.flock(self.file,fcntl.LOCK_EX|fcntl.LOCK_NB)
            else:
                import msvcrt
                self.file.seek(0,2)
                if self.file.tell()==0:self.file.write(b'0');self.file.flush()
                self.file.seek(0);msvcrt.locking(self.file.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            self.file.close()
            raise RuntimeError('EXECUTION_OWNER_ALREADY_ACTIVE') from None
    def close(self):
        if not self.file.closed:
            if fcntl is not None:fcntl.flock(self.file,fcntl.LOCK_UN)
            else:
                import msvcrt
                self.file.seek(0);msvcrt.locking(self.file.fileno(),msvcrt.LK_UNLCK,1)
            self.file.close()
    def __enter__(self): return self
    def __exit__(self,*args): self.close()

class FakeBroker:
    def __init__(self,path,starting_equity=100000.0,policy=RiskPolicy()):
        if not isfinite(starting_equity) or starting_equity<=0:
            raise ValueError('INVALID_STARTING_EQUITY')
        self.path=str(path)
        self.policy=policy
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        with self.db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS paper_state(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE IF NOT EXISTS paper_orders(id TEXT PRIMARY KEY,payload TEXT,status TEXT);
            CREATE TABLE IF NOT EXISTS paper_events(seq INTEGER PRIMARY KEY AUTOINCREMENT,at_utc TEXT,kind TEXT,payload TEXT);
            CREATE TABLE IF NOT EXISTS paper_equity(at_utc TEXT PRIMARY KEY,payload TEXT);
            ''')
            defaults={'starting_equity':starting_equity,'cash':starting_equity,'peak':starting_equity,
                      'mdd':0.0,'position':None,'halted':False,'halt_reason':None,'last_bar':None,
                      'session':None,'session_start_equity':starting_equity,'policy':asdict(policy),'last_decision':None}
            for k,v in defaults.items():
                db.execute('INSERT OR IGNORE INTO paper_state VALUES(?,?)',(k,json.dumps(v)))
            if self.get(db,'policy')!=asdict(policy):
                raise ValueError('PERSISTED_RISK_POLICY_MISMATCH')
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.execute('PRAGMA busy_timeout=10000')
        try:
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback();raise
        finally:
            db.close()
    def get(self,db,key):
        return json.loads(db.execute('SELECT value FROM paper_state WHERE key=?',(key,)).fetchone()[0])
    def set(self,db,key,value):
        db.execute('UPDATE paper_state SET value=? WHERE key=?',(json.dumps(value,allow_nan=False),key))
    def event(self,db,kind,payload,at=None):
        db.execute('INSERT INTO paper_events(at_utc,kind,payload) VALUES(?,?,?)',
                   ((at or datetime.now(timezone.utc)).isoformat(),kind,json.dumps(payload,allow_nan=False)))
    def lookup(self,intent):
        with self.db() as db:
            r=db.execute('SELECT payload,status FROM paper_orders WHERE id=?',(intent,)).fetchone()
            return {**json.loads(r[0]),'status':r[1]} if r else None
    def submit(self,intent,contract,signal,reference_price,behavior='ACKNOWLEDGED'):
        if not CONTRACT.fullmatch(contract) or signal.side not in ('LONG','SHORT'):
            raise ValueError('INVALID_FAKE_ORDER')
        if behavior not in ('ACKNOWLEDGED','REJECTED','UNKNOWN'):
            raise ValueError('INVALID_FAKE_SCENARIO')
        if not isfinite(reference_price) or reference_price<=0:
            raise ValueError('INVALID_REFERENCE_PRICE')
        distances=(signal.stop_distance_points,signal.target_distance_points)
        if any(v is None or not isfinite(v) or v<=0 for v in distances):
            raise ValueError('INVALID_PROTECTION')
        utc(signal.as_of)
        payload={'id':intent,'contract':contract,'side':signal.side,'quantity':1,'reference':reference_price,
                 'signal_at':utc(signal.as_of).isoformat(),
                 'stop_distance':ceil(distances[0]/0.25)*0.25,'target_distance':floor(distances[1]/0.25)*0.25}
        with self.db() as db:
            old=db.execute('SELECT payload,status FROM paper_orders WHERE id=?',(intent,)).fetchone()
            if old:
                if json.loads(old[0])!=payload:
                    raise ValueError('IDEMPOTENCY_PAYLOAD_MISMATCH')
                return old[1]
            if self.get(db,'halted') or self.get(db,'position') or db.execute("SELECT 1 FROM paper_orders WHERE status IN ('ACKNOWLEDGED','UNKNOWN')").fetchone():
                raise RuntimeError('PAPER_ENTRY_BLOCKED')
            cash=self.get(db,'cash')
            risk=payload['stop_distance']*2+2*self.policy.commission_per_side_usd+self.policy.slippage_ticks_per_side
            remaining=self.get(db,'session_start_equity')*self.policy.max_daily_loss_fraction+cash-self.get(db,'session_start_equity')
            if risk>min(cash*self.policy.max_risk_per_trade_fraction,remaining):
                raise RuntimeError('RISK_BUDGET_INSUFFICIENT')
            db.execute('INSERT INTO paper_orders VALUES(?,?,?)',(intent,json.dumps(payload),behavior))
            self.event(db,'ORDER_'+behavior,{'intent_id':intent,'quantity':1},signal.as_of)
        if behavior=='UNKNOWN':
            raise TimeoutError('SIMULATED_AMBIGUOUS_ORDER_RESULT')
        return behavior
    def halt(self,reason='USER_KILL_SWITCH'):
        with self.db() as db:
            self.set(db,'halted',True);self.set(db,'halt_reason',reason)
            db.execute("UPDATE paper_orders SET status='CANCELED' WHERE status='ACKNOWLEDGED'")
            self.event(db,'HALTED',{'reason':reason})
        # Existing protective stops remain active; unknown orders remain unresolved.
    def cancel(self,intent):
        with self.db() as db:
            row=db.execute('SELECT status FROM paper_orders WHERE id=?',(intent,)).fetchone()
            if row and row[0]=='ACKNOWLEDGED':
                db.execute("UPDATE paper_orders SET status='CANCELED' WHERE id=?",(intent,))
                self.event(db,'ORDER_CANCELED',{'intent_id':intent})
                return True
            return False
    def record_decision(self,decision):
        from .portable import validate_decision
        validate_decision(decision)
        with self.db() as db:
            self.set(db,'last_decision',decision)
            self.event(db,'DECISION',{'decision_id':decision['decision_id'],'side':decision['signal']['side'],
                                      'reason':decision['signal']['reason_code']},utc(decision['decision_at_utc']))
    def _exit(self,db,pos,reference,reason,at):
        direction=1 if pos['side']=='LONG' else -1
        price=reference-direction*self.policy.slippage_ticks_per_side*0.25
        gross=(price-pos['entry_price'])*direction*2
        self.set(db,'cash',self.get(db,'cash')+gross-self.policy.commission_per_side_usd)
        self.set(db,'position',None)
        self.event(db,'POSITION_CLOSED',{'intent_id':pos['intent_id'],'entry_price':pos['entry_price'],
                                        'exit_price':price,'net_pnl_usd':gross-2*self.policy.commission_per_side_usd,
                                        'reason':reason},at)
    def on_bar(self,bar:Bar):
        stamp=utc(bar.close_time)
        with self.db() as db:
            previous=self.get(db,'last_bar')
            if previous and stamp<=utc(previous):
                return False
            pos=self.get(db,'position')
            cash=self.get(db,'cash')
            sid=session_id(stamp-timedelta(minutes=5))
            if self.get(db,'session')!=sid:
                equity=cash+((bar.open-pos['entry_price'])*(1 if pos['side']=='LONG' else -1)*2 if pos else 0)
                self.set(db,'session',sid);self.set(db,'session_start_equity',equity)
            if not self.get(db,'halted') and not pos:
                orders=db.execute("SELECT id,payload FROM paper_orders WHERE status='ACKNOWLEDGED'").fetchall()
                for intent,payload in orders:
                    order=json.loads(payload)
                    if utc(order['signal_at'])>=stamp:
                        continue
                    if stamp-utc(order['signal_at'])!=timedelta(minutes=5):
                        db.execute("UPDATE paper_orders SET status='CANCELED' WHERE id=?",(intent,))
                        self.event(db,'STALE_ENTRY_CANCELED',{'intent_id':intent},stamp);continue
                    direction=1 if order['side']=='LONG' else -1
                    entry=bar.open+direction*self.policy.slippage_ticks_per_side*0.25
                    risk=order['stop_distance']*2+2*self.policy.commission_per_side_usd+self.policy.slippage_ticks_per_side
                    remaining=self.get(db,'session_start_equity')*self.policy.max_daily_loss_fraction+cash-self.get(db,'session_start_equity')
                    if risk>min(cash*self.policy.max_risk_per_trade_fraction,remaining):
                        db.execute("UPDATE paper_orders SET status='REJECTED' WHERE id=?",(intent,));continue
                    pos={'intent_id':intent,'contract':order['contract'],'side':order['side'],'quantity':1,'entry_price':entry,
                         'entry_at':(stamp-timedelta(minutes=5)).isoformat(),'stop_price':entry-direction*order['stop_distance'],
                         'target_price':entry+direction*order['target_distance'],'protective_oco_active':True}
                    db.execute("UPDATE paper_orders SET status='FILLED' WHERE id=?",(intent,))
                    self.set(db,'cash',cash-self.policy.commission_per_side_usd)
                    self.set(db,'position',pos)
                    self.event(db,'ORDER_FILLED_WITH_FAKE_OCO',pos,stamp-timedelta(minutes=5))
            if pos:
                direction=1 if pos['side']=='LONG' else -1
                if not pos.get('protective_oco_active'):
                    self.set(db,'halted',True);self.set(db,'halt_reason','PROTECTIVE_EXIT_MISSING')
                    self._exit(db,pos,bar.open,'FAKE_EMERGENCY_FLATTEN',stamp)
                elif (bar.low<=pos['stop_price'] if direction==1 else bar.high>=pos['stop_price']):
                    reference=min(bar.open,pos['stop_price']) if direction==1 else max(bar.open,pos['stop_price'])
                    self._exit(db,pos,reference,'STOP_FIRST_OR_GAP',stamp)
                elif (bar.high>=pos['target_price'] if direction==1 else bar.low<=pos['target_price']):
                    self._exit(db,pos,pos['target_price'],'TARGET',stamp)
            pos=self.get(db,'position');cash=self.get(db,'cash')
            unrealized=(bar.close-pos['entry_price'])*(1 if pos['side']=='LONG' else -1)*2 if pos else 0
            equity=cash+unrealized
            session_start=self.get(db,'session_start_equity')
            peak=max(self.get(db,'peak'),equity)
            mdd=max(self.get(db,'mdd'),1-equity/peak)
            self.set(db,'peak',peak);self.set(db,'mdd',mdd);self.set(db,'last_bar',stamp.isoformat())
            if equity-session_start<=-session_start*self.policy.max_daily_loss_fraction or mdd>=0.02:
                if self.get(db,'position'):
                    self._exit(db,self.get(db,'position'),bar.close,'FAKE_RISK_LIMIT_FLATTEN',stamp)
                self.set(db,'halted',True);self.set(db,'halt_reason','LOSS_LIMIT_REACHED')
                db.execute("UPDATE paper_orders SET status='CANCELED' WHERE status='ACKNOWLEDGED'")
                cash=self.get(db,'cash');equity=cash;unrealized=0.0
                mdd=max(mdd,1-equity/peak);self.set(db,'mdd',mdd)
            db.execute('INSERT INTO paper_equity VALUES(?,?)',(stamp.isoformat(),json.dumps({'at_utc':stamp.isoformat(),
                'equity_usd':equity,'cash_usd':cash,'unrealized_pnl_usd':unrealized,'mark_price':bar.close,'bar':{
                    'open':bar.open,'high':bar.high,'low':bar.low,'close':bar.close,'volume':bar.volume},'mdd_fraction':mdd})))
        return True
    def snapshot(self):
        with self.db() as db:
            state={k:json.loads(v) for k,v in db.execute('SELECT key,value FROM paper_state')}
            orders=[{**json.loads(p),'status':s} for p,s in db.execute('SELECT payload,status FROM paper_orders ORDER BY rowid DESC LIMIT 100')]
            curve=[json.loads(p) for (p,) in db.execute('SELECT payload FROM paper_equity ORDER BY at_utc DESC LIMIT 1000')][::-1]
            events=[{'seq':seq,'at_utc':at,'kind':kind,**json.loads(p)} for seq,at,kind,p in db.execute('SELECT seq,at_utc,kind,payload FROM paper_events ORDER BY seq DESC LIMIT 200')]
            latest=curve[-1] if curve else {'equity_usd':state['cash'],'unrealized_pnl_usd':0}
            return {'mode':'FAKE_PAPER','broker_mutations_enabled':False,'state':state,'orders':orders,
                    'working_orders':[o for o in orders if o['status'] in ('ACKNOWLEDGED','UNKNOWN')],
                    'position':state['position'],'equity_curve':curve,'events':events,
                    'equity_usd':latest['equity_usd'],'unrealized_pnl_usd':latest['unrealized_pnl_usd'],
                    'return_fraction':latest['equity_usd']/state['starting_equity']-1,'mdd_fraction':state['mdd']}

class PaperCoordinator:
    """Only the exact offline FakeBroker can receive development order intents."""
    def __init__(self,broker:FakeBroker,ledger:OrderLedger):
        if type(broker) is not FakeBroker:
            raise TypeError('DEVELOPMENT_FAKE_BROKER_REQUIRED')
        self.broker,self.ledger=broker,ledger
    def reconcile(self):
        safe=True
        for intent,status in self.ledger.outstanding():
            broker=self.broker.lookup(intent)
            if broker is None or broker['status']=='UNKNOWN':
                if status!='UNKNOWN': self.ledger.transition(intent,'UNKNOWN')
                self.broker.halt('UNRESOLVED_ORDER_RESULT');safe=False
            elif broker['status']!=status:
                # PREPARED without a recorded send may not infer a submission.
                if status=='PREPARED':
                    self.ledger.transition(intent,'UNKNOWN');self.broker.halt('ORDER_STATE_MISMATCH');safe=False
                else:
                    self.ledger.transition(intent,broker['status'],intent)
        pos=self.broker.snapshot()['position']
        if pos and (pos.get('protective_oco_active') is not True or pos.get('quantity') != 1
                    or self.ledger.status(pos.get('intent_id')) != 'FILLED'):
            self.broker.halt('PROTECTIVE_EXIT_MISSING');safe=False
        return safe
    def submit(self,intent,contract,signal,price,behavior='ACKNOWLEDGED'):
        if not self.reconcile() or self.broker.snapshot()['state']['halted']:
            return 'BLOCKED'
        if not self.ledger.prepare(intent,contract,signal.side,1):
            return 'DUPLICATE_OR_OUTSTANDING'
        self.ledger.transition(intent,'SENT')
        try:
            status=self.broker.submit(intent,contract,signal,price,behavior)
            self.ledger.transition(intent,status,intent)
            return status
        except TimeoutError:
            self.ledger.transition(intent,'UNKNOWN',intent)
            self.broker.halt('UNRESOLVED_ORDER_RESULT')
            return 'UNKNOWN'
        except (RuntimeError,ValueError):
            self.ledger.transition(intent,'REJECTED')
            return 'REJECTED'
