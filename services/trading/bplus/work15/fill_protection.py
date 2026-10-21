"""Durable real-fill protection state, independent of PG entry lease/model swaps.

It never treats an ACK, synthetic price, or empty error response as a position.
Remote exit transmission still uses ProtectiveExecutor and an attested gate.
"""
import hashlib,json,math,re,time
from decimal import Decimal
from .pinned_protection import levels_for_confirmed_fill

class FillProtection:
    def __init__(self,journal,contract):
        self.journal=journal;self.db=journal.db;self.contract=contract
        self.db.execute('CREATE TABLE IF NOT EXISTS work15_fill_prices (id TEXT PRIMARY KEY, order_no TEXT NOT NULL, contract TEXT NOT NULL, quantity INTEGER NOT NULL, price TEXT NOT NULL, side TEXT NOT NULL, order_date TEXT NOT NULL, digest TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS work15_protection_started (command_id TEXT PRIMARY KEY, confirmed_at REAL NOT NULL, position_id TEXT NOT NULL)')
        self.last={'status':'AWAITING_AUTHORITATIVE_RECONCILIATION','exit_transport_ready':False}
    def capture_tc3(self,body):
        if body.get('svc_id')!='CH01':raise ValueError('POSITIVE_TC3_EXECUTION_REQUIRED')
        required=('ordr_no','ordr_dt','ccls_no','ccls_dt','is_cd','s_b_ccd','ccls_q','ccls_prc')
        if any(not str(body.get(k,'')).strip() for k in required):raise ValueError('FILL_FIELDS_MISSING')
        if body['is_cd'].strip()!=self.contract or body['s_b_ccd'] not in ('1','2'):
            raise ValueError('FILL_SCOPE_INVALID')
        if not all(re.fullmatch(r'\d{8}',body[k]) for k in ('ccls_dt','ordr_dt')):raise ValueError('FILL_DATE_REQUIRED')
        q=Decimal(str(body['ccls_q']));p=Decimal(str(body['ccls_prc']))
        if q!=q.to_integral_value() or q<=0 or not p.is_finite() or p<=0 or p%Decimal('.25'):
            raise ValueError('FILL_QUANTITY_OR_PRICE_INVALID')
        key=':'.join(str(body[k]) for k in ('ccls_dt','ordr_no','ccls_no'))
        side='BUY' if body['s_b_ccd']=='2' else 'SELL'
        values=(str(body['ordr_no']),self.contract,int(q),str(p),side,body['ordr_dt'])
        digest=hashlib.sha256(json.dumps(values).encode()).hexdigest()
        old=self.db.execute('SELECT digest FROM work15_fill_prices WHERE id=?',(key,)).fetchone()
        if old and old[0]!=digest:
            self.journal.latch();raise ValueError('FILL_REPLAY_CONFLICT')
        if not old:
            with self.db:self.db.execute('INSERT INTO work15_fill_prices VALUES(?,?,?,?,?,?,?,?)',(key,*values,digest))
        return not bool(old)
    def reconcile(self,positions,orders,fills):
        # Caller supplies ONLY complete same-account SDK-success pages.
        positions=[r for r in positions if r.get('IsuCodeVal')==self.contract and Decimal(str(r.get('BalQty',0)))!=0]
        # LS DEMO can report cancellation as a separate order row. Only
        # net a cancellation against its *explicitly linked* original order,
        # with exact contract/date, one-to-one identity and quantity checks.
        # Never assume adjacency, order of rows or equal quantities implies
        # linkage; ambiguous links must remain pending and fail closed.
        scoped=[r for r in orders if r.get('IsuCodeVal')==self.contract]
        indexed={}
        for row in scoped:
            identity=(str(row.get('OrdDt','')).strip(),
                      str(row.get('OvrsFutsOrdNo','')).strip())
            if not all(identity) or identity in indexed:
                raise ValueError('BROKER_ORDER_IDENTITY_MISSING_OR_DUPLICATED')
            indexed[identity]=row
        applied={}
        for row in scoped:
            canceled=int(row['CancQty'])
            if canceled<=0:continue
            original=str(row.get('OvrsFutsOrgOrdNo','')).strip()
            own=str(row.get('OvrsFutsOrdNo','')).strip()
            if not original or original==own:continue
            identity=(str(row.get('OrdDt','')).strip(),original)
            if identity not in indexed:continue
            parent=indexed[identity]
            # Reject duplicate applications and avoid double-counting if
            # the original row already reflects its own cancellation.
            if int(parent['CancQty'])>0:
                raise ValueError('BROKER_CANCEL_DOUBLE_COUNT_RISK')
            applied[identity]=applied.get(identity,0)+canceled
        # The observed LS DEMO cancel event also appears in reverse form:
        # an unfilled original row points to the distinct cancel-order ID.
        # Only reconcile a unique same-date, same-side cancellation with
        # positive canceled quantity and no ambiguous competing linkage.
        for row in scoped:
            date=str(row.get('OrdDt','')).strip()
            own=str(row.get('OvrsFutsOrdNo','')).strip()
            linked=str(row.get('OvrsFutsOrgOrdNo','')).strip()
            identity=(date,own)
            if not linked or linked==own or (date,linked) not in indexed:
                continue
            target=indexed[(date,linked)]
            if int(row['CancQty']) or int(row['ExecQty']) or int(row['RjtQty']):
                continue
            cancel_qty=int(target['CancQty'])
            if (cancel_qty<=0 or int(target['ExecQty'])!=0
                or int(target['RjtQty'])!=0
                or int(row['OrdQty'])-int(row['ExecQty'])<=0):
                continue
            if row.get('BnsTpCode')!=target.get('BnsTpCode'):
                raise ValueError('BROKER_CANCEL_SIDE_MISMATCH')
            # The standalone cancel record must not also point to another
            # existing original, or the same quantity could be applied twice.
            other=str(target.get('OvrsFutsOrgOrdNo','')).strip()
            if other and other!=linked and (date,other) in indexed:
                raise ValueError('BROKER_CANCEL_LINK_AMBIGUOUS')
            if applied.get(identity):
                raise ValueError('BROKER_CANCEL_LINK_AMBIGUOUS')
            applied[identity]=cancel_qty
        active=[]
        effective_remaining={}
        for row in scoped:
            identity=(str(row.get('OrdDt','')).strip(),
                      str(row.get('OvrsFutsOrdNo','')).strip())
            remaining=(int(row['OrdQty'])-int(row['ExecQty'])
                       -int(row['CancQty'])-int(row['RjtQty'])
                       -applied.get(identity,0))
            if remaining<0:raise ValueError('BROKER_ORDER_QUANTITY_INCONSISTENT')
            effective_remaining[identity]=remaining
            if remaining:active.append(row)
        unknown=self.journal.state()['unknown_count']
        if not positions:
            self.last={'status':'FLAT_CONFIRMED' if not active and not unknown else 'FLAT_WITH_PENDING_OR_UNKNOWN',
                       'pending_count':len(active),'unknown_command_count':unknown,
                       'active_order_evidence':[{
                           'order_id_sha256':hashlib.sha256(str(row.get('OvrsFutsOrdNo','')).encode()).hexdigest()[:12],
                           'ord_qty':int(row['OrdQty']),'exec_qty':int(row['ExecQty']),
                           'cancel_qty':int(row['CancQty']),'reject_qty':int(row['RjtQty']),
                           'remaining':effective_remaining[(str(row['OrdDt']).strip(),str(row['OvrsFutsOrdNo']).strip())],
                           'order_type':str(row.get('OrdPtnCode',''))[:12],
                           'order_status':str(row.get('OrdStatCode',''))[:12]
                       } for row in active[:5]],
                       'exit_transport_ready':False}
            return self.last
        if (len(positions)!=1 or Decimal(str(positions[0]['BalQty']))<=0 or
            Decimal(str(positions[0]['BalQty']))!=Decimal(str(positions[0]['BalQty'])).to_integral_value()):
            raise ValueError('POSITION_SCOPE_OR_QUANTITY_REQUIRES_MANUAL_RECONCILIATION')
        position=positions[0];side='BUY' if position['BnsTpCode']=='2' else 'SELL' if position['BnsTpCode']=='1' else None
        if side is None:raise ValueError('POSITION_SIDE_UNKNOWN')
        matches=[]
        for cmd,broker in self.db.execute("SELECT id,broker_id FROM command WHERE tr='CIDBT00100' AND broker_id IS NOT NULL"):
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='work15_protection_consent'").fetchone():
                active_consent=self.db.execute('SELECT closed FROM work15_protection_consent WHERE command_id=?',(cmd,)).fetchone()
                if active_consent is None or active_consent[0]:continue
            try:plan=self.journal.entry_risk(cmd)
            except Exception:continue
            if plan['side']!=side or plan['contract']!=self.contract:continue
            date=None
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='work15_command_scope'").fetchone():
                scope=self.db.execute('SELECT trade_date FROM work15_command_scope WHERE command_id=?',(cmd,)).fetchone()
                if not scope:continue
                date=scope[0]
            prices=list(self.db.execute('SELECT quantity,price,side FROM work15_fill_prices WHERE order_no=? AND contract=?'+(' AND order_date=?' if date else ''),(broker,self.contract,*([date] if date else []))))
            remote=[r for r in fills if str(r.get('OvrsFutsOrdNo',''))==broker and r.get('IsuCodeVal')==self.contract and (date is None or r.get('OrdDt')==date)]
            total=sum(q for q,p,s in prices)
            position_qty=int(Decimal(str(position['BalQty'])))
            # Entry may have been partially reduced by an owned protective
            # exit. Use only broker orders tied to this pinned command and
            # require the position to equal confirmed entry minus confirmed
            # reducing fills. Unowned fills never reduce the expectation.
            attempts=[]
            if self.db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='work15_protective_attempt'"
            ).fetchone():
                attempts=list(self.db.execute(
                    "SELECT c.broker_id FROM work15_protective_attempt a "
                    "JOIN command c ON c.id=a.command_id "
                    "WHERE a.entry_id=? AND a.operation='NEW'",(cmd,)))
            exit_orders=[]
            for (exit_no,) in attempts:
                if not exit_no:continue
                exit_matches=[r for r in orders if str(r.get('OvrsFutsOrdNo',''))==str(exit_no)
                         and r.get('IsuCodeVal')==self.contract
                         and (date is None or r.get('OrdDt')==date)]
                if len(exit_matches)!=1:exit_orders=[];break
                exit_orders.extend(exit_matches)
            if len(exit_orders)!=len([x for x in attempts if x[0]]):continue
            exit_filled=sum(int(r.get('ExecQty',0)) for r in exit_orders)
            if (total<1 or total>plan['quantity'] or exit_filled<0 or
                total-exit_filled!=position_qty or
                any(s!=side for q,p,s in prices) or
                sum(int(r.get('ExecQty',0)) for r in remote)!=total):
                continue
            # Broker execution rows and TC3 may aggregate differently.
            # Compare independently confirmed position average to TC3 VWAP.
            price=sum(Decimal(str(p))*q for q,p,s in prices)/total
            # Broker average cost after partial reductions may differ from
            # the original entry VWAP (settlement/accounting adjustments).
            # Accept the entry VWAP for the immutable protective levels only
            # when no reducing execution has occurred, or the broker still
            # reports the identical average.
            if Decimal(str(position['PchsPrc']))!=price:continue
            matches.append((cmd,price,position_qty))
        if len(matches)!=1:
            self.last={'status':'POSITION_FILL_PLAN_NOT_UNIQUELY_RECONCILED','exit_transport_ready':False}
            return self.last
        cmd,price,confirmed_qty=matches[0]
        levels=levels_for_confirmed_fill(self.journal,cmd,confirmed_fill_price=float(price),broker_fill_confirmed=True)
        position_id=str(position.get('PosNo',''))
        if not position_id:raise ValueError('BROKER_POSITION_ID_REQUIRED')
        with self.db:self.db.execute('INSERT OR IGNORE INTO work15_protection_started VALUES(?,?,?)',(cmd,time.time(),position_id))
        self.last={'status':'CONFIRMED_FILL_PROTECTION_LEVELS_READY','levels':levels,
                   'confirmed_entry_price':float(price),
                   'position_id':str(position.get('PosNo','')),'position_side':side,
                   'pending_count':len(active),'position_quantity':confirmed_qty,'exit_transport_ready':False}
        return self.last
    def trigger(self,last_price):
        if self.last.get('status')!='CONFIRMED_FILL_PROTECTION_LEVELS_READY':return None
        if type(last_price) not in (int,float) or not math.isfinite(last_price) or last_price<=0:
            raise ValueError('FRESH_PRICE_REQUIRED')
        x=self.last['levels'];side=self.last['position_side']
        if (side=='BUY' and last_price<=x['stop_price']) or (side=='SELL' and last_price>=x['stop_price']):return 'STOP'
        if (side=='BUY' and last_price>=x['target_price']) or (side=='SELL' and last_price<=x['target_price']):return 'TARGET'
        start=self.db.execute('SELECT confirmed_at FROM work15_protection_started WHERE command_id=?',(x['command_id'],)).fetchone()
        if start and time.time()-start[0]>=x['horizon_minutes']*60:return 'HORIZON_FROM_CONFIRMED_RECEIPT'
        return None
    def status(self):
        result=dict(self.last)
        provider=getattr(self,'transport_readiness',None)
        proof=provider() if callable(provider) else {'ready':False}
        result['exit_transport_ready']=proof.get('ready') is True
        result['exit_transport_evidence']=proof
        return result
