"""Versioned multi-contract FakeBroker; preserves v1 broker and risk limits.

Reuses v1 durable transaction/audit primitives. No external/account transport.
SQLite fencing protects writers sharing this database; NOT a multi-host service.
"""
from dataclasses import asdict
from datetime import timedelta
from math import ceil,floor
import json,sqlite3
from .risk import AccountRisk
from .policy import size_contracts,finite
from .validation import content_hash
from ..paper import FakeBroker
from ..data import utc,CONTRACT,session_id

class BPlusFakeBroker(FakeBroker):
    def __init__(self,path,starting_equity=100000.,*,owner='python',now,lease_seconds=30,config=None):
        super().__init__(path,starting_equity)
        self.owner=owner;self.lease_seconds=lease_seconds
        self.config=config or {'max_contracts':20,'commission_side':1.,'slippage_ticks_side':1,'margin_per_contract':2000.,'portfolio_risk_fraction':.01,'gap_stress_multiplier':1.5,'soft_buffer_usd':50.}
        if not finite(*self.config.values()) or any(v<0 for v in self.config.values()):raise ValueError('INVALID_FAKE_CONFIG')
        with self.db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS bplus_lease(id INTEGER PRIMARY KEY CHECK(id=1),owner TEXT,fence INTEGER,expires TEXT);
            CREATE TABLE IF NOT EXISTS bplus_fills(execution_id TEXT PRIMARY KEY,payload TEXT);
            CREATE TABLE IF NOT EXISTS bplus_consumed(kind TEXT,id TEXT,PRIMARY KEY(kind,id));
            ''')
            defaults={'bplus_config':self.config,'bplus_risk':AccountRisk(self.get(db,'starting_equity')).to_dict(),
                      'cplus_required_after':None,'cplus_snapshot_hash':None,'bplus_last_decision':None,'last_exit_ids':[],
                      'broker_connected':True,'risk_policy_version':'BPLUS_RESEARCH_2.0.0'}
            for k,v in defaults.items():db.execute('INSERT OR IGNORE INTO paper_state VALUES(?,?)',(k,json.dumps(v)))
            if self.get(db,'bplus_config')!=self.config or self.get(db,'starting_equity')!=starting_equity:raise ValueError('IMMUTABLE_BPLUS_POLICY_OR_E0_MISMATCH')
        self.fence=self.acquire(now)
    def submit(self,*args,**kwargs):
        raise PermissionError('USE_VERSIONED_FAKE_BPLUS_COORDINATOR')
    def cancel(self,intent,*,now):
        with self.db() as db:
            self.check_fence(db,now)
            result=db.execute("UPDATE paper_orders SET status='CANCELED' WHERE id=? AND status IN ('ACKNOWLEDGED','PARTIAL')",(intent,))
            return result.rowcount==1
    def acquire(self,now):
        with self.db() as db:
            row=db.execute('SELECT owner,fence,expires FROM bplus_lease WHERE id=1').fetchone()
            if row and utc(row[2])>utc(now):raise RuntimeError('EXECUTION_OWNER_ALREADY_ACTIVE')
            fence=row[1]+1 if row else 1
            db.execute('INSERT OR REPLACE INTO bplus_lease VALUES(1,?,?,?)',(self.owner,fence,(utc(now)+timedelta(seconds=self.lease_seconds)).isoformat()))
            return fence
    def check_fence(self,db,now):
        row=db.execute('SELECT owner,fence,expires FROM bplus_lease WHERE id=1').fetchone()
        if not row or row[:2]!=(self.owner,self.fence) or utc(row[2])<=utc(now):raise RuntimeError('STALE_EXECUTION_FENCE')
    def renew(self,now):
        with self.db() as db:
            self.check_fence(db,now)
            db.execute('UPDATE bplus_lease SET expires=? WHERE id=1',((utc(now)+timedelta(seconds=self.lease_seconds)).isoformat(),))
    def risk(self,db):
        r=AccountRisk(**self.get(db,'bplus_risk'))
        if r.initial_equity!=self.get(db,'starting_equity'):raise RuntimeError('IMMUTABLE_E0_CORRUPTION')
        return r
    def fills(self,db):return [json.loads(p) for p, in db.execute('SELECT payload FROM bplus_fills ORDER BY rowid')]
    def record_fill(self,db,fill):
        old=db.execute('SELECT payload FROM bplus_fills WHERE execution_id=?',(fill['execution_id'],)).fetchone()
        if old:
            if json.loads(old[0])!=fill:raise ValueError('EXECUTION_ID_PAYLOAD_CONFLICT')
            return False
        db.execute('INSERT INTO bplus_fills VALUES(?,?)',(fill['execution_id'],json.dumps(fill,sort_keys=True,allow_nan=False)));return True
    def open_risk(self,pos):
        return sum((abs(x['entry_price']-x['stop_price'])*2*self.config['gap_stress_multiplier']+2*self.config['commission_side']+self.config['slippage_ticks_side'])*x['quantity'] for x in pos['lots']) if pos else 0.
    def params(self,db,equity,risk_fraction,stop,target,*,expanded=False):
        pos=self.get(db,'position');orders=[json.loads(p) for p, in db.execute("SELECT payload FROM paper_orders WHERE status IN ('ACKNOWLEDGED','PARTIAL','UNKNOWN')")]
        open_qty=pos['quantity'] if pos else 0
        pending_risk=sum(o['quantity_remaining']*o['per_contract_stressed_loss_usd'] for o in orders)
        pending_qty=sum(o['quantity_remaining'] for o in orders)
        session_start=self.get(db,'session_start_equity')
        return {**self.config,'equity':equity,'initial_equity':self.get(db,'starting_equity'),'session_start_equity':session_start,
                'session_pnl':equity-session_start,'stop_points':stop,'target_points':target,
                'free_margin':max(0,equity-(open_qty+pending_qty)*self.config['margin_per_contract']),
                'open_risk':self.open_risk(pos),'pending_risk':pending_risk,'risk_fraction':risk_fraction,
                'account_state':self.risk(db).state,'orders_known':not any(o.get('unknown') for o in orders),
                'reconciled':self.reconcile_db(db),'mode':'FAKE_PAPER','expanded_validation_passed':expanded}
    def reconcile_db(self,db):
        if not self.get(db,'broker_connected'):return False
        if db.execute("SELECT 1 FROM paper_orders WHERE status='UNKNOWN'").fetchone():return False
        fills=self.fills(db);qty=sum(f['quantity']*(1 if f['kind']=='ENTRY' else -1) for f in fills)
        pos=self.get(db,'position')
        return qty==(pos['quantity'] if pos else 0) and (not pos or all(x['protective_oco_active'] for x in pos['lots']))
    def reconcile(self):
        with self.db() as db:return self.reconcile_db(db)
    def submit_bplus(self,candidate,quantity,now,risk_fraction,*,behavior='ACKNOWLEDGED'):
        if behavior not in ('ACKNOWLEDGED','UNKNOWN','REJECTED'):raise ValueError('INVALID_FAKE_BEHAVIOR')
        if type(quantity) is not int or quantity<1:raise ValueError('INTEGER_CONTRACTS_REQUIRED')
        if not CONTRACT.fullmatch(candidate['contract']) or candidate['side'] not in ('LONG','SHORT'):raise ValueError('ACTUAL_MNQ_MONTH_REQUIRED')
        if not finite(candidate['entry_reference'],candidate['stop_points'],candidate['target_points']) or min(candidate['entry_reference'],candidate['stop_points'],candidate['target_points'])<=0:raise ValueError('INVALID_PROTECTION')
        if abs(candidate['entry_reference']/.25-round(candidate['entry_reference']/.25))>1e-8:raise ValueError('ACTUAL_CONTRACT_OFF_TICK')
        stop=ceil(candidate['stop_points']/.25)*.25;target=floor(candidate['target_points']/.25)*.25
        if target<.25:raise ValueError('TARGET_BELOW_ONE_TICK')
        oid=candidate['signal_id'];fingerprint=content_hash({'candidate':candidate,'quantity':quantity,'risk_fraction':risk_fraction})
        with self.db() as db:
            self.check_fence(db,now)
            old=db.execute('SELECT payload,status FROM paper_orders WHERE id=?',(oid,)).fetchone()
            if old:
                if json.loads(old[0])['request_hash']!=fingerprint:raise ValueError('IDEMPOTENCY_PAYLOAD_MISMATCH')
                return old[1]
            if self.get(db,'halted') or self.get(db,'position') or not self.reconcile_db(db) or self.get(db,'cplus_required_after'):
                return 'BLOCKED'
            if db.execute("SELECT 1 FROM paper_orders WHERE status IN ('ACKNOWLEDGED','PARTIAL','UNKNOWN')").fetchone():return 'BLOCKED'
            for kind in ('setup_id','signal_id'):
                if db.execute('SELECT 1 FROM bplus_consumed WHERE kind=? AND id=?',(kind,candidate[kind])).fetchone():return 'CONSUMED_SIGNAL'
            params=self.params(db,self.get(db,'cash'),risk_fraction,stop,target,expanded=candidate.get('expanded_validation_passed') is True)
            size=size_contracts(params)
            if quantity>size['quantity']:return 'RISK_REJECTED'
            payload={**candidate,'quantity':quantity,'quantity_remaining':quantity,'filled_quantity':0,'stop_distance':stop,'target_distance':target,
                     'signal_at':utc(now).isoformat(),'per_contract_stressed_loss_usd':size['per_contract_stressed_loss_usd'],
                     'risk_fraction':risk_fraction,'request_hash':fingerprint,'unknown':behavior=='UNKNOWN',
                     'exit_policy_version':candidate.get('exit_policy_version','FIXED_HARD_2.0.0')}
            db.execute('INSERT INTO paper_orders VALUES(?,?,?)',(oid,json.dumps(payload,allow_nan=False),behavior))
            for kind in ('setup_id','signal_id'):db.execute('INSERT INTO bplus_consumed VALUES(?,?)',(kind,candidate[kind]))
            self.event(db,'BPLUS_ORDER_'+behavior,{'intent_id':oid,'quantity':quantity,'scope':'FAKE_ONLY'},utc(now))
            return behavior
    def _close_lot(self,db,pos,lot,reference,reason,at):
        direction=1 if pos['side']=='LONG' else -1
        price=reference-direction*self.config['slippage_ticks_side']*.25
        q=lot['quantity'];gross=(price-lot['entry_price'])*direction*2*q
        self.set(db,'cash',self.get(db,'cash')+gross-q*self.config['commission_side'])
        pos['lots'].remove(lot);pos['quantity']-=q
        pos['realized_trade_pnl_usd']=pos.get('realized_trade_pnl_usd',0)+gross-2*q*self.config['commission_side']
        pending=db.execute('SELECT payload FROM paper_orders WHERE id=?',(pos['intent_id'],)).fetchone()
        if pending:
            order=json.loads(pending[0]);order['quantity_remaining']=0
            db.execute("UPDATE paper_orders SET payload=?,status=CASE WHEN status='PARTIAL' THEN 'CANCELED' ELSE status END WHERE id=?",(json.dumps(order),pos['intent_id']))
        fill={'execution_id':lot['execution_id']+'-exit','order_id':pos['intent_id'],'trade_id':pos['intent_id'],
              'kind':'EXIT','at_utc':utc(at).isoformat(),'quantity':q,'price':price,'confirmed':True,'trade_fully_closed':pos['quantity']==0}
        self.record_fill(db,fill)
        r=self.risk(db)
        if pos['quantity']==0:r.closed(reason)
        self.set(db,'bplus_risk',r.to_dict())
        self.set(db,'position',pos if pos['quantity'] else None)
        self.set(db,'cplus_required_after',utc(at).isoformat());self.set(db,'last_exit_ids',[pos['setup_id'],pos['signal_id']])
        self.event(db,'POSITION_CLOSED',{'intent_id':pos['intent_id'],'quantity':q,'reason':reason,'strategy_id':pos.get('strategy_id'),'strategy_version':pos.get('strategy_version'),'trade_fully_closed':pos['quantity']==0,'trade_net_pnl_usd':pos['realized_trade_pnl_usd'] if not pos['quantity'] else None,'exit_price':price,'net_pnl_usd':gross-2*q*self.config['commission_side']},utc(at))
    def on_tick(self,price,now):
        """Hard exits require no completed 5m bar and ignore any AI opinion."""
        if not finite(price) or price<=0:raise ValueError('INVALID_ACTUAL_CONTRACT_PRICE')
        with self.db() as db:
            self.check_fence(db,now);self._protect(db,price,price,price,now)
            self._mark(db,price,now)
    def protect_bar(self,bar,now):
        """Completed one-minute OHLC protective checks; never creates a fill.

        Stop-first conservatism applies when both boundaries occur inside the
        minute. New entries still use the existing completed-five-minute path.
        """
        if utc(bar.close_time)>utc(now):raise ValueError('PROTECTION_BAR_FUTURE')
        with self.db() as db:
            self.check_fence(db,now)
            self._protect(db,bar.open,bar.high,bar.low,bar.close_time)
            self._mark(db,bar.close,bar.close_time)
    def _protect(self,db,open_price,high,low,at):
        pos=self.get(db,'position')
        if not pos:return
        long=pos['side']=='LONG'
        for lot in list(pos['lots']):
            if not lot['protective_oco_active']:self._close_lot(db,pos,lot,open_price,'PROTECTION_MISSING',at)
            elif low<=lot['stop_price'] if long else high>=lot['stop_price']:
                reference=min(open_price,lot['stop_price']) if long else max(open_price,lot['stop_price'])
                self._close_lot(db,pos,lot,reference,'HARD_STOP_FIRST_OR_GAP',at)
            elif high>=lot['target_price'] if long else low<=lot['target_price']:
                self._close_lot(db,pos,lot,lot['target_price'],'FINAL_HARD_TP',at)
    def _mark(self,db,price,at):
        pos=self.get(db,'position');direction=1 if pos and pos['side']=='LONG' else -1
        unreal=sum((price-lot['entry_price'])*2*direction*lot['quantity'] for lot in pos['lots']) if pos else 0.
        equity=self.get(db,'cash')+unreal;r=self.risk(db);r.mark(equity);self.set(db,'bplus_risk',r.to_dict())
        day_breach=equity-self.get(db,'session_start_equity')<=-self.get(db,'session_start_equity')*.01
        if day_breach and r.state not in ('HARD_LOCKOUT','SOFT_PAUSE'):
            if r.state!='PAUSED':r.pause_generation+=1
            r.state='PAUSED';self.set(db,'bplus_risk',r.to_dict())
        if (r.state=='HARD_LOCKOUT' or day_breach) and pos:
            for lot in list(pos['lots']):self._close_lot(db,pos,lot,price,'HARD_LOCKOUT_EMERGENCY' if r.state=='HARD_LOCKOUT' else 'DAILY_RISK_LIMIT',at)
            equity=self.get(db,'cash');unreal=0.
        if r.state in ('SOFT_PAUSE','HARD_LOCKOUT','PAUSED'):
            db.execute("UPDATE paper_orders SET status='CANCELED' WHERE status IN ('ACKNOWLEDGED','PARTIAL')")
        peak=max(self.get(db,'peak'),equity);mdd=max(self.get(db,'mdd'),1-equity/peak)
        self.set(db,'peak',peak);self.set(db,'mdd',mdd)
        db.execute('INSERT OR REPLACE INTO paper_equity VALUES(?,?)',(utc(at).isoformat(),json.dumps({'at_utc':utc(at).isoformat(),'equity_usd':equity,'unrealized_pnl_usd':unreal,'mark_price':price,'mdd_fraction':mdd})))
    def on_bar(self,bar,*,fill_limit=None):
        """Fake next-bar fill, real integer partials, lot-specific immutable OCO."""
        if fill_limit is not None and (type(fill_limit) is not int or fill_limit<1):raise ValueError('INVALID_PARTIAL_FILL_LIMIT')
        t=utc(bar.close_time)
        with self.db() as db:
            self.check_fence(db,t)
            if t.minute%5 or t.second or t.microsecond:raise ValueError('COMPLETED_FIVE_MINUTE_BAR_REQUIRED')
            previous=self.get(db,'last_bar')
            if previous and t-utc(previous)>timedelta(minutes=5):
                db.execute("UPDATE paper_orders SET status='CANCELED' WHERE status IN ('ACKNOWLEDGED','PARTIAL')")
            if previous and t<=utc(previous):return False
            sid=session_id(t-timedelta(minutes=5))
            if self.get(db,'session')!=sid:
                pos=self.get(db,'position');direction=1 if pos and pos['side']=='LONG' else -1
                equity=self.get(db,'cash')+(sum((bar.open-l['entry_price'])*2*direction*l['quantity'] for l in pos['lots']) if pos else 0)
                self.set(db,'session',sid);self.set(db,'session_start_equity',equity)
            # Existing stops/TP always precede new partial fills and candidate analysis.
            self._protect(db,bar.open,bar.open,bar.open,t-timedelta(minutes=5));self._mark(db,bar.open,t-timedelta(minutes=5))
            if self.reconcile_db(db) and self.risk(db).state not in ('SOFT_PAUSE','HARD_LOCKOUT','PAUSED') and not self.get(db,'halted') and not self.get(db,'cplus_required_after'):
                for oid,payload in db.execute("SELECT id,payload FROM paper_orders WHERE status IN ('ACKNOWLEDGED','PARTIAL')").fetchall():
                    order=json.loads(payload)
                    elapsed=t-utc(order['signal_at'])
                    if elapsed<=timedelta(0):continue
                    if elapsed>timedelta(minutes=15):
                        db.execute("UPDATE paper_orders SET status='CANCELED' WHERE id=?",(oid,));continue
                    # A completed bar received after its close cannot fill a
                    # newly generated order at an already elapsed next open.
                    # Wait for the first bar whose open follows the signal.
                    if t-timedelta(minutes=5)<utc(order['signal_at']):continue
                    q=min(order['quantity_remaining'],fill_limit or order['quantity_remaining'])
                    direction=1 if order['side']=='LONG' else -1
                    entry=bar.open+direction*self.config['slippage_ticks_side']*.25
                    pos=self.get(db,'position')
                    # Recheck total order risk/margin at fill after gaps and account changes.
                    equity=self.get(db,'cash')+(sum((bar.open-l['entry_price'])*2*direction*l['quantity'] for l in pos['lots']) if pos else 0)
                    params=self.params(db,equity,order['risk_fraction'],order['stop_distance'],order['target_distance'],expanded=order.get('expanded_validation_passed') is True)
                    params['pending_risk']=max(0,params['pending_risk']-order['quantity_remaining']*order['per_contract_stressed_loss_usd'])
                    params['free_margin']+=order['quantity_remaining']*self.config['margin_per_contract']
                    check=size_contracts(params)
                    trade_remaining=max(0,equity*check.get('risk_fraction_applied',0)-self.open_risk(pos))
                    safe=min(check['quantity'],int(trade_remaining//order['per_contract_stressed_loss_usd']))
                    if q>safe:
                        db.execute("UPDATE paper_orders SET status='REJECTED' WHERE id=?",(oid,));continue
                    execution_id=oid+'-fill-'+str(order['filled_quantity'])
                    lot={'execution_id':execution_id,'entry_at_utc':(t-timedelta(minutes=5)).isoformat(),'quantity':q,'entry_price':entry,
                         'stop_price':entry-direction*order['stop_distance'],'target_price':entry+direction*order['target_distance'],
                         'original_stop_price':entry-direction*order['stop_distance'],'original_target_price':entry+direction*order['target_distance'],
                         'exit_policy_version':order['exit_policy_version'],'early_exit_policy':order.get('early_exit_policy',{}),'protective_oco_active':True}
                    pos=pos or {'intent_id':oid,'contract':order['contract'],'side':order['side'],'quantity':0,'lots':[],
                                'setup_id':order['setup_id'],'signal_id':order['signal_id'],'strategy_id':order.get('strategy_id'),'strategy_version':order.get('version'),'stop_price':lot['stop_price'],'target_price':lot['target_price'],'protective_oco_active':True}
                    pos['lots'].append(lot);pos['quantity']+=q
                    self.set(db,'position',pos);self.set(db,'cash',equity-q*self.config['commission_side'])
                    order['filled_quantity']+=q;order['quantity_remaining']-=q
                    db.execute('UPDATE paper_orders SET payload=?,status=? WHERE id=?',(json.dumps(order),'PARTIAL' if order['quantity_remaining'] else 'FILLED',oid))
                    self.record_fill(db,{'execution_id':execution_id,'order_id':oid,'trade_id':oid,'kind':'ENTRY','at_utc':(t-timedelta(minutes=5)).isoformat(),'quantity':q,'price':entry,'confirmed':True})
            self._protect(db,bar.open,bar.high,bar.low,t);self._mark(db,bar.close,t)
            self.set(db,'last_bar',t.isoformat())
        return True
    def halt(self,reason='USER_KILL_SWITCH',*,now=None):
        with self.db() as db:
            if now is not None:self.check_fence(db,now)
            self.set(db,'halted',True);self.set(db,'halt_reason',reason)
            db.execute("UPDATE paper_orders SET status='CANCELED' WHERE status IN ('ACKNOWLEDGED','PARTIAL')")
            self.event(db,'HALTED',{'reason':reason,'scope':'FAKE_ONLY'},utc(now) if now is not None else None)
    def tighten_stop(self,lot_id,new_stop,now,*,reviewed_policy_hash):
        with self.db() as db:
            self.check_fence(db,now);pos=self.get(db,'position')
            if not pos or len(reviewed_policy_hash)!=64:return False
            lot=next((l for l in pos['lots'] if l['execution_id']==lot_id),None)
            if not lot or not finite(new_stop) or new_stop% .25:return False
            policy=lot.get('early_exit_policy',{})
            if policy.get('approved') is not True or policy.get('allow_tighten') is not True or content_hash(policy)!=reviewed_policy_hash:return False
            # Original final TP is immutable; only favorable stop movement.
            if not (lot['stop_price']<=new_stop<lot['target_price'] if pos['side']=='LONG' else lot['target_price']<new_stop<=lot['stop_price']):return False
            lot['stop_price']=new_stop;self.set(db,'position',pos);return True
    def approved_early_exit(self,trigger,price,now):
        if not finite(price) or price<=0:raise ValueError('INVALID_PRICE')
        with self.db() as db:
            self.check_fence(db,now)
            # Hard exits win when an early-exit signal arrives at the same tick.
            self._protect(db,price,price,price,now)
            pos=self.get(db,'position')
            if not pos:return False
            if trigger.get('kind') not in ('PRICE','CONFIRMED_BAR','NEWS','TIME','THESIS'):return False
            if not trigger.get('verified') or not trigger.get('available_at_utc') or utc(trigger['available_at_utc'])>utc(now):return False
            closed=False
            for lot in list(pos['lots']):
                policy=lot.get('early_exit_policy',{})
                if policy.get('approved') is not True or trigger['kind'] not in policy.get('allowed_triggers',[]):continue
                digest=content_hash(policy)
                if digest!=trigger.get('policy_hash') or digest in pos.get('used_early_policies',[]):continue
                held=(utc(now)-utc(lot['entry_at_utc'])).total_seconds()
                kind=trigger['kind'];condition=False
                if kind=='TIME':condition=policy.get('min_hold_seconds',0)>0 and held>=policy['min_hold_seconds']
                elif kind in ('PRICE','CONFIRMED_BAR'):
                    level=policy.get('invalidation_price')
                    condition=finite(level) and (price<=level if pos['side']=='LONG' else price>=level)
                    if kind=='CONFIRMED_BAR':condition=condition and 1<=policy.get('confirmation_bars',0)<=3 and trigger.get('completed_confirmations',0)>=policy['confirmation_bars']
                elif kind in ('THESIS','NEWS'):
                    condition=(policy.get('validated_model_version')==trigger.get('model_version') and bool(policy.get('validated_model_version'))
                               and len(trigger.get('evidence_hash',''))==64 and finite(trigger.get('invalidation_metric'),policy.get('invalidation_threshold'))
                               and trigger['invalidation_metric']<=policy['invalidation_threshold'])
                if not condition:continue
                partial=policy.get('partial_quantity')
                if partial is not None:
                    if type(partial) is not int or partial<1:continue
                    if partial<lot['quantity']:
                        pos['lots'].remove(lot)
                        residual={**lot,'quantity':lot['quantity']-partial}
                        lot={**lot,'quantity':partial,'execution_id':lot['execution_id']+'-approved-partial'}
                        pos['lots'].extend((residual,lot))
                pos.setdefault('used_early_policies',[]).append(digest)
                self._close_lot(db,pos,lot,price,'APPROVED_EARLY_'+trigger['kind'],now);closed=True
            self._mark(db,price,now)
            return closed
    def resume(self,proof,now):
        with self.db() as db:
            self.check_fence(db,now);r=self.risk(db)
            if not self.reconcile_db(db) or not r.conditional_resume(proof):return False
            self.set(db,'bplus_risk',r.to_dict());self.event(db,'CONDITIONAL_REDUCED_RESUME',{'evidence_hash':proof['evidence_hash']},utc(now));return True
    def disconnect(self,now):
        with self.db() as db:self.check_fence(db,now);self.set(db,'broker_connected',False)
    def snapshot(self):
        result=super().snapshot()
        with self.db() as db:
            result.update(bplus_version='2.0.0',account_risk=self.get(db,'bplus_risk'),fills=self.fills(db),
                          reconciled=self.reconcile_db(db),cplus_required_after=self.get(db,'cplus_required_after'),
                          working_orders=[o for o in result['orders'] if o['status'] in ('ACKNOWLEDGED','PARTIAL','UNKNOWN')],
                          decision=self.get(db,'bplus_last_decision'),lease_scope='SHARED_SQLITE_ONLY_NOT_DISTRIBUTED')
        return result
