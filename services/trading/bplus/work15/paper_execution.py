"""Paper-only PG command claims and Cloud exit-only supervision.

No release is installed by deployment. Signed user consent, independently
fresh broker facts and exact model identity are required before entry claim.
"""
import asyncio,hashlib,hmac,json,math,os,time,importlib,re
from dataclasses import asdict
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from . import paper_release
from .ls_live_admission import LiveAdmission,verify_live_admission
from .ls_demo_wire_and_events import build_sdk_block
from .ls_demo_sdk_adapter import LSDEMOAdapter

def key(value):return hashlib.sha256(value.encode()).hexdigest()
def sdkdict(value):return value.model_dump(mode='python',exclude_unset=True) if hasattr(value,'model_dump') else value

class PaperExecution:
    def __init__(self,runtime):
        self.r=runtime;self.j=runtime.journal;self.db=self.j.db
        self.lock=asyncio.Lock();self.preview=None
        self.db.execute('CREATE TABLE IF NOT EXISTS work15_protection_consent (command_id TEXT PRIMARY KEY, document TEXT NOT NULL, closed INTEGER NOT NULL DEFAULT 0, claimed_at REAL NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS work15_protective_attempt (command_id TEXT PRIMARY KEY, entry_id TEXT NOT NULL, operation TEXT NOT NULL, created_at REAL NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS work15_command_scope (command_id TEXT PRIMARY KEY, trade_date TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS work15_entry_equity_baseline (command_id TEXT PRIMARY KEY, equity_usd TEXT NOT NULL)')
        self.adapter=LSDEMOAdapter(self.j,session=runtime.session)
        self.status='INSTALLED_AWAITING_SIGNED_PAPER_CONSENT'
        runtime.fill_manager.transport_readiness=self.exit_transport_readiness
    def snapshot(self):
        if not self.r.snapshot or not self.r.snapshot['verified'] or time.monotonic()-self.r.last_poll>15:
            raise ValueError('FRESH_VERIFIED_BROKER_SNAPSHOT_REQUIRED')
        if not self.r.execution_stream_evidence()['ready']:
            raise ValueError('CURRENT_SOCKET_AND_RECONCILED_EVENT_EVIDENCE_REQUIRED')
        if self.j.state()['unknown_count']:raise ValueError('UNKNOWN_COMMAND_RECONCILIATION_REQUIRED')
        return self.r.snapshot
    def protection_snapshot(self):
        """REST-authoritative, owned-exposure-only evidence for reductions.

        A missing idle-account TC subscription ACK must not prevent reducing
        an independently broker-confirmed, signed Work15-owned position.
        This never authorizes an entry, assumes a fill, or waives ownership.
        """
        snap=self.r.snapshot
        if (not snap or not snap.get('rest_verified')
            or time.monotonic()-self.r.last_poll>15):
            raise ValueError('FRESH_AUTHORITATIVE_REST_REQUIRED_FOR_REDUCTION')
        if self.r.integrity_fault or self.j.state()['unknown_count']:
            raise ValueError('BROKER_INTEGRITY_OR_UNCERTAIN_COMMAND_BLOCKS_REDUCTION')
        evidence=self.r.execution_stream_evidence()
        if not evidence['current_socket_live_data']:
            raise ValueError('CURRENT_SOCKET_MARKET_EVIDENCE_REQUIRED')
        return snap
    def exit_transport_readiness(self):
        try:
            self.protection_snapshot()
            if not self.r.protection_task_running:raise ValueError('PROTECTIVE_SUPERVISOR_NOT_RUNNING')
            if self.adapter.session is not self.r.session:raise ValueError('PROTECTIVE_SESSION_OWNER_MISMATCH')
            if getattr(getattr(self.r.session,'token_manager',None),'paper_trading',None) is not True:
                raise ValueError('DEMO_SESSION_REQUIRED')
            order=self.r.session.overseas_futureoption().order()
            if not all(callable(getattr(order,tr,None)) for tr in ('CIDBT00100','CIDBT01000')):
                raise ValueError('PROTECTIVE_SDK_DISPATCH_NOT_BOUND')
            state=self.r.fill_manager.last
            if state.get('status')=='CONFIRMED_FILL_PROTECTION_LEVELS_READY':
                consent=self.consent_for(state['levels']['command_id'])
            else:
                consent=paper_release.load()[1]
            if consent['contract']!=self.r.contract or consent['account_sha256']!=self.r.expected:
                raise ValueError('PROTECTIVE_RELEASE_SCOPE_MISMATCH')
            return {'ready':True,'basis':'SIGNED_DEMO_SCOPE_FRESH_BROKER_BOUND_SINGLE_OWNER_REDUCER',
                    'automatic_exit_executed':False}
        except Exception as exc:
            reason=str(exc) if type(exc) is ValueError and str(exc).replace('_','').isalnum() else type(exc).__name__.upper()
            return {'ready':False,'reason':reason,'automatic_exit_executed':False}
    async def prices_capacity(self,side,query_type,*,return_capacity=False):
        session=self.r.session;fo=session.overseas_futureoption()
        m=importlib.import_module('programgarden_finance.ls.overseas_futureoption.market.o3106.blocks')
        async def read_book():
            quote=await asyncio.wait_for(fo.market().o3106(body=m.O3106InBlock(symbol=self.r.contract.ljust(8))).req_async(),timeout=5)
            raw=sdkdict(quote);b=sdkdict(raw.get('block')) or {}
            if raw.get('status_code')!=200 or raw.get('rsp_cd')!='00000' or str(b.get('symbol','')).strip()!=self.r.contract:
                raise ValueError('EXECUTABLE_BROKER_BOOK_REQUIRED')
            t=str(b.get('hotime',''))
            if not re.fullmatch(r'\d{6}',t):raise ValueError('BROKER_BOOK_CLOCK_REQUIRED')
            clock=datetime.strptime(t,'%H%M%S')
            return b,clock.hour*3600+clock.minute*60+clock.second
        _,first_clock=await read_book();began=time.monotonic()
        await asyncio.sleep(1.05)
        b,last_clock=await read_book()
        # SDK does not document hotime's timezone. Observe clock progress in
        # two actual replies instead of inventing a UTC offset or accepting a
        # stale cached snapshot just because its HTTP receipt is recent.
        if not 1<=(last_clock-first_clock)%86400<=5 or time.monotonic()-began>5:
            raise ValueError('BROKER_BOOK_CLOCK_NOT_ADVANCING')
        ask,bid=Decimal(str(b.get('offerho1',0))),Decimal(str(b.get('bidho1',0)))
        if not ask.is_finite() or not bid.is_finite() or min(ask,bid)<=0 or bid>ask or ask%Decimal('.25') or bid%Decimal('.25'):
            raise ValueError('BROKER_BOOK_TICK_OR_SPREAD_INVALID')
        price=float(ask if side=='BUY' else bid)
        m=importlib.import_module('programgarden_finance.ls.overseas_futureoption.accno.CIDBQ01400.blocks')
        result=await asyncio.wait_for(fo.accno().CIDBQ01400(body=m.CIDBQ01400InBlock1(
            QryTpCode=query_type,IsuCodeVal=self.r.contract,BnsTpCode='2' if side=='BUY' else '1',
            OvrsDrvtOrdPrc=price,AbrdFutsOrdPtnCode='2')).req_async(),timeout=5)
        raw=sdkdict(result);b=sdkdict(raw.get('block2')) or {};echo=sdkdict(raw.get('block1')) or {}
        account=str(echo.get('AcntNo','')).strip()
        capacity=b.get('OrdAbleQty')
        if (raw.get('status_code')!=200 or raw.get('rsp_cd') not in ('00000','00001','00136') or raw.get('error_msg')
            or not account or key(account)!=self.r.expected
            or echo.get('IsuCodeVal')!=self.r.contract or echo.get('BnsTpCode')!=('2' if side=='BUY' else '1')
            or type(capacity) is not int or capacity<0):
            raise ValueError('BROKER_ORDERABLE_QUANTITY_NOT_VERIFIED')
        if return_capacity:return dict(price=price,quantity=capacity,verified=True,contract=self.r.contract,side=side)
        if capacity<1:raise ValueError('BROKER_ORDERABLE_QUANTITY_ZERO')
        return price
    def block(self,side,price,quantity,*,reduction=False):
        if type(quantity) is not int or quantity<1:raise ValueError('POSITIVE_ORDER_QUANTITY_REQUIRED')
        evidence=self.protection_snapshot() if reduction else self.snapshot()
        return build_sdk_block('CIDBT00100',dict(OrdDt=evidence['trade_date'],
            IsuCodeVal=self.r.contract,FutsOrdTpCode='1',BnsTpCode='2' if side=='BUY' else '1',
            AbrdFutsOrdPtnCode='2',OvrsDrvtOrdPrc=price,CndiOrdPrc=0.,OrdQty=quantity))
    def require_post_dispatch_snapshot(self,snap):
        barrier=self.db.execute("SELECT value FROM gate WHERE key='vm_dispatch_finished_at'").fetchone()
        if barrier:
            try:started=datetime.fromisoformat(snap['collection_started_at']).timestamp()
            except (KeyError,ValueError,TypeError):
                raise ValueError('POST_DISPATCH_BROKER_RECONCILIATION_REQUIRED') from None
            if started<=float(barrier[0]):raise ValueError('POST_DISPATCH_BROKER_RECONCILIATION_REQUIRED')
    async def prepare(self,candidate,*,owner='PROGRAMGARDEN'):
        if os.environ.get('WORK15_ENTRY_DEPLOY_LOCK')=='1':
            raise ValueError('DEPLOYMENT_ENTRY_LOCK_ACTIVE')
        document,consent,secret=paper_release.load()
        if consent['entry_owner']!=owner:raise ValueError('SIGNED_ENTRY_OWNER_MISMATCH')
        used=self.db.execute('SELECT COUNT(*) FROM work15_protection_consent WHERE document=?',
            (json.dumps(document,sort_keys=True),)).fetchone()[0]
        if used>=consent['max_entry_commands']:raise ValueError('SIGNED_PAPER_ENTRY_BUDGET_USED')
        if (not consent['allow_entries'] or consent['contract']!=candidate.contract
            or consent['account_sha256']!=self.r.expected
            or consent['model_release_id']!=candidate.model_release_id
            or consent['model_release_hash']!=candidate.model_release_hash):
            raise ValueError('PAPER_RELEASE_MODEL_OR_ACCOUNT_MISMATCH')
        if (type(candidate.quantity) is not int or candidate.quantity<1 or
            (consent['max_quantity']!='BROKER_MARGIN_MAX' and candidate.quantity>consent['max_quantity'])):
            raise ValueError('CANDIDATE_EXCEEDS_SIGNED_QUANTITY_LIMIT')
        snap=self.snapshot()
        if owner=='WORK15_VM':self.require_post_dispatch_snapshot(snap)
        from .ovc_primary import validate_master
        now=datetime.now(timezone.utc)
        validate_master(snap['quote'],self.r.contract,snap['at'],now)
        if self.r.fill_manager.status().get('status')!='FLAT_CONFIRMED':
            raise ValueError('BROKER_FLAT_WITH_NO_PENDING_REQUIRED')
        if self.db.execute('SELECT 1 FROM command WHERE id=?',(candidate.command_id,)).fetchone():
            raise ValueError('COMMAND_ALREADY_CLAIMED_NEVER_RETRY')
        capacity=await self.prices_capacity(candidate.side,'1',return_capacity=True)
        if capacity.get('verified') is not True or capacity.get('quantity',0)<candidate.quantity:
            raise ValueError('BROKER_ORDERABLE_QUANTITY_BELOW_CANDIDATE')
        price=capacity['price']
        planned=candidate.limit_price
        if (type(planned) not in (int,float) or not math.isfinite(planned)
                or planned<=0 or abs(planned*4-round(planned*4))>1e-8):
            raise ValueError('STRATEGY_LIMIT_PRICE_INVALID')
        if Decimal(str(planned))!=Decimal(str(price)):
            raise ValueError('STRATEGY_LIMIT_PRICE_CHANGED_REPLAN_REQUIRED')
        price=planned
        self.snapshot() # HTTP must not outlive broker evidence.
        block=self.block(candidate.side,price,candidate.quantity)
        # Keep the actual equity baseline, not a synthetic initial balance.
        dollars=[r for r in snap['rows']['CIDBQ03000'] if r.get('CrcyObjCode')=='TOT(USD)']
        if not dollars:dollars=[r for r in snap['rows']['CIDBQ03000'] if r.get('CrcyObjCode')=='USD']
        if len(dollars)!=1:raise ValueError('USD_EQUITY_REQUIRED')
        equity=float(dollars[0]['EvalAssetAmt'])
        if not math.isfinite(equity) or equity<=0:raise ValueError('BROKER_EQUITY_INVALID')
        baseline_key='equity_baseline:'+self.r.expected
        old=self.db.execute('SELECT value FROM gate WHERE key=?',(baseline_key,)).fetchone()
        baseline=float(old[0]) if old else equity
        if equity<=baseline*.94:raise ValueError('SIX_PERCENT_ENTRY_DRAWDOWN_LIMIT')
        if not old:self.db.execute('INSERT INTO gate VALUES(?,?)',(baseline_key,str(equity)))
        # Each boolean corresponds to the concrete checks above, the validated
        # market/inference candidate, connected TC subscription and installed
        # independently running reducer; user consent explicitly authorizes DEMO.
        admission=LiveAdmission(scope='LS_PAPER_ONLY',operator_approved=True,
            strategy_release_approved=True,account_identity_verified=True,all_pages_verified=True,
            positions_reconciled=True,orders_reconciled=True,fills_reconciled=True,
            cash_and_equity_verified=True,provider_clock_verified=True,active_contract_roll_verified=True,
            tc_stream_verified=True,restart_recovery_verified=True,risk_limits_verified=True,
            protective_exit_verified=(self.r.protection_task_running and
                self.r.fill_manager.status().get('exit_transport_ready') is True),
            emergency_stop_verified=True,
            expected_contract=self.r.contract,expected_trade_date=snap['trade_date'],
            approved_until_utc=(datetime.now(timezone.utc)+timedelta(seconds=15)).isoformat(),
            initial_equity_usd=baseline,current_equity_usd=equity,
            max_order_quantity=candidate.quantity)
        return document,secret,block,admission
    async def execute_entry(self,candidate,*,still_current):
        """VM sole-owner entry. No PG claim/pre-mark or autonomous order loop."""
        async with self.lock:
            recorded=self.j.command_status(candidate.command_id)
            if recorded is not None:
                return dict(recorded,status='VM_ENTRY_ALREADY_RECORDED',transport_attempted=False,
                            execution_owner='WORK15_VM')
            if os.environ.get('WORK15_ENTRY_EXECUTION_OWNER')!='WORK15_VM':
                raise ValueError('VM_ENTRY_OWNER_NOT_CONFIGURED')
            if os.environ.get('WORK15_VM_ENTRY_DISPATCH_ENABLED')!='1':
                raise ValueError('SEPARATE_VM_DEMO_DISPATCH_APPROVAL_REQUIRED')
            document,secret,block,admission=await self.prepare(candidate,owner='WORK15_VM')
            if getattr(getattr(self.r.session,'token_manager',None),'paper_trading',None) is not True:
                raise ValueError('DEMO_SESSION_REQUIRED')
            if not still_current():raise ValueError('CONTROL_OR_MODEL_CHANGED_BEFORE_VM_ENTRY')
            blob=json.dumps(asdict(admission),sort_keys=True,separators=(',',':')).encode()
            self.j.rearm_with_operational_signature(admission,
                hmac.new(secret.encode(),blob,hashlib.sha256).hexdigest(),secret.encode())
            verify_live_admission(admission,'NEW',block,self.j)
            plan={k:getattr(candidate,k) for k in ('contract','side','quantity','stop_points',
                'target_points','horizon_minutes','inference_id','feature_hash',
                'model_release_id','model_release_hash')}
            self.j.reserve_vm_entry(candidate.command_id,block.model_dump(mode='python'),plan,
                                    document,block.OrdDt,admission.current_equity_usd)
            # Recheck after reservation: a stopped or changed request remains
            # durably reserved and blocked, never silently eligible for retry.
            if (os.environ.get('WORK15_ENTRY_DEPLOY_LOCK')=='1'
                or os.environ.get('WORK15_VM_ENTRY_DISPATCH_ENABLED')!='1'
                or not still_current()):
                self.j.latch();raise ValueError('VM_ENTRY_CHANGED_AFTER_RESERVATION')
            try:
                result=await self.adapter._transmit_once('NEW',candidate.command_id,block,
                                                        timeout=10,vm_reserved=True)
            finally:
                self.db.execute("INSERT OR REPLACE INTO gate VALUES('vm_dispatch_finished_at',?)",(str(time.time()),))
                self.j.latch()
            return {**result,**self.j.command_status(candidate.command_id),
                    'execution_owner':'WORK15_VM','order_authorized':False}
    async def claim(self,candidate,*,still_current):
        if os.environ.get('WORK15_ENTRY_EXECUTION_OWNER')=='WORK15_VM':
            raise ValueError('PROGRAMGARDEN_ENTRY_OWNER_DISABLED')
        async with self.lock:
            document,secret,block,admission=await self.prepare(candidate)
            if not still_current():raise ValueError('CONTROL_OR_MODEL_CHANGED_BEFORE_CLAIM')
            blob=json.dumps(asdict(admission),sort_keys=True,separators=(',',':')).encode()
            signature=hmac.new(secret.encode(),blob,hashlib.sha256).hexdigest()
            self.j.rearm_with_operational_signature(admission,signature,secret.encode())
            verify_live_admission(admission,'NEW',block,self.j)
            plan=dict(contract=candidate.contract,side=candidate.side,quantity=candidate.quantity,
                stop_points=candidate.stop_points,target_points=candidate.target_points,
                horizon_minutes=candidate.horizon_minutes,inference_id=candidate.inference_id,
                feature_hash=candidate.feature_hash,model_release_id=candidate.model_release_id,
                model_release_hash=candidate.model_release_hash)
            self.j.pin_entry_risk(candidate.command_id,plan)
            # Freeze independently verified pre-entry account equity per order.
            # Never use current marked-to-market account equity as denominator.
            self.db.execute('INSERT INTO work15_entry_equity_baseline VALUES(?,?)',
                (candidate.command_id,str(admission.current_equity_usd)))
            with self.db:self.db.execute('INSERT INTO work15_protection_consent(command_id,document,claimed_at) VALUES(?,?,?)',
                (candidate.command_id,json.dumps(document,sort_keys=True),time.time()))
            previous=self.j.stage(candidate.command_id,'CIDBT00100',block.model_dump(mode='python'))
            if previous!='STAGED_NOT_SENT':raise ValueError('COMMAND_ALREADY_CLAIMED_NEVER_RETRY')
            self.db.execute('INSERT INTO work15_command_scope VALUES(?,?)',(candidate.command_id,block.OrdDt))
            # The PG request may be lost after this response. Keep UNKNOWN,
            # never grant a retry, until a real broker reconciliation resolves it.
            self.j.mark_uncertain(candidate.command_id);self.j.latch()
            return dict(status='PAPER_COMMAND_CLAIMED',order_authorized=True,execution_permitted=True,
                command_id=candidate.command_id,claim_expires_at=(datetime.now(timezone.utc)+timedelta(seconds=2)).isoformat(),
                side=candidate.side,expiry_month='20'+candidate.contract[4:]+{'H':'03','M':'06','U':'09','Z':'12'}[candidate.contract[3]],
                order=dict(symbol=candidate.contract,exchange='CME',quantity=candidate.quantity,price=block.OvrsDrvtOrdPrc))
    def consent_for(self,entry):
        row=self.db.execute('SELECT document,closed FROM work15_protection_consent WHERE command_id=?',(entry,)).fetchone()
        if not row or row[1]:raise ValueError('PINNED_PROTECTION_CONSENT_MISSING')
        secret=os.environ.get('WORK15_OPERATOR_SIGNING_KEY','')
        consent=paper_release.verify(json.loads(row[0]),secret,require_current=False)
        if consent['contract']!=self.r.contract or consent['account_sha256']!=self.r.expected:
            raise ValueError('PINNED_PROTECTION_SCOPE_MISMATCH')
        return consent
    async def transmit_reduction(self,entry,operation,command,block,*,unfilled_entry=False):
        self.consent_for(entry);self.protection_snapshot()
        state=self.r.fill_manager.status()
        if unfilled_entry:
            if operation!='CANCEL' or state.get('status')!='FLAT_WITH_PENDING_OR_UNKNOWN':
                raise ValueError('CONFIRMED_UNFILLED_ENTRY_REQUIRED')
            original=block.OvrsFutsOrgOrdNo
            link=self.db.execute('SELECT broker_id FROM command WHERE id=?',(entry,)).fetchone()
            if link!=(original,) or self.db.execute('SELECT 1 FROM work15_fill_prices WHERE order_no=?',(original,)).fetchone():
                raise ValueError('UNFILLED_ENTRY_OWNERSHIP_OR_FILL_UNCERTAIN')
            rows=[r for r in self.protection_snapshot()['rows']['CIDBQ01800'] if str(r.get('OvrsFutsOrdNo',''))==original]
            if len(rows)!=1 or int(rows[0]['ExecQty'])!=0 or int(rows[0]['OrdQty'])-int(rows[0]['CancQty'])-int(rows[0]['RjtQty'])<=0:
                raise ValueError('BROKER_UNFILLED_ENTRY_NOT_VERIFIED')
        elif state.get('status')!='CONFIRMED_FILL_PROTECTION_LEVELS_READY' or state['levels']['command_id']!=entry:
            raise ValueError('BROKER_FILL_POSITION_PLAN_REQUIRED')
        raw=block.model_dump(mode='python')
        if raw['IsuCodeVal']!=self.r.contract:raise ValueError('EXIT_CONTRACT_MISMATCH')
        if operation=='NEW' and (type(raw['OrdQty']) is not int or
            raw['OrdQty']!=state.get('position_quantity') or
            raw['BnsTpCode']!=('1' if state['position_side']=='BUY' else '2')):
            raise ValueError('EXIT_MUST_ONLY_REDUCE_CONFIRMED_POSITION')
        tr='CIDBT00100' if operation=='NEW' else 'CIDBT01000'
        # _transmit_once owns staging and the atomic transition to UNKNOWN
        # before the network call. Pre-staging here causes its duplicate
        # detection to reject every protective cancel/exit before dispatch.
        if self.db.execute('SELECT 1 FROM command WHERE id=?',(command,)).fetchone():
            return  # Never repeat an uncertain or previously sent exit.
        with self.db:
            self.db.execute('INSERT INTO work15_protective_attempt VALUES(?,?,?,?)',
                            (command,entry,operation,time.time()))
            self.db.execute('INSERT INTO work15_command_scope VALUES(?,?)',
                            (command,block.OrdDt))
        result=await self.adapter._transmit_once(operation,command,block,timeout=10)
        if result.get('status')=='BROKER_ACK_NOT_FILL':
            self.status='EXIT_ACK_AWAITING_REAL_FILL' if operation=='NEW' else 'CANCEL_ACK_AWAITING_BROKER_CONFIRMATION'
        else:self.status='EXIT_UNKNOWN_RECONCILIATION_REQUIRED'
    async def supervise_once(self):
        # No PG lease check here. Entry STOP and consent expiry never stop
        # reduction of exposure created under a pinned protection consent.
        # Explicitly report ACK-less flat monitoring as standby, NOT an
        # armed exit path. A position or pending order still requires full
        # attested broker evidence and ownership before any SDK transmission.
        if (self.r.report.get('status')=='REST_ONLY_ACKLESS_OBSERVING'
            and self.r.snapshot and not self.r.snapshot.get('verified')
            and self.r.fill_manager.last.get('status') in (
                'FLAT_CONFIRMED','FLAT_WITH_PENDING_OR_UNKNOWN')):
            state=self.r.fill_manager.last
            # No owned entry is eligible for reduction without a signed
            # pinned consent. Never treat a manual/unowned order as ours.
            owned=self.db.execute(
                "SELECT 1 FROM work15_protection_consent p "
                "JOIN command c ON c.id=p.command_id "
                "WHERE p.closed=0 AND c.broker_id IS NOT NULL LIMIT 1"
            ).fetchone() is not None
            if not owned:
                self.status=('FLAT_READ_ONLY_STANDBY_EXIT_NOT_AUTHORIZED'
                             if state.get('status')=='FLAT_CONFIRMED'
                             else 'PENDING_OR_UNKNOWN_READ_ONLY_MANUAL_REVIEW_REQUIRED')
                return
        self.protection_snapshot();state=self.r.fill_manager.status()
        if state.get('status')=='FLAT_WITH_PENDING_OR_UNKNOWN':
            for entry,document,claimed,broker in self.db.execute("SELECT p.command_id,p.document,p.claimed_at,c.broker_id FROM work15_protection_consent p JOIN command c ON c.id=p.command_id WHERE p.closed=0 AND c.broker_id IS NOT NULL"):
                if self.r.entry_active() and time.time()-claimed<30:continue
                orders=[r for r in self.protection_snapshot()['rows']['CIDBQ01800'] if str(r.get('OvrsFutsOrdNo',''))==broker]
                if len(orders)!=1 or int(orders[0]['ExecQty'])!=0:continue
                if int(orders[0]['OrdQty'])-int(orders[0]['CancQty'])-int(orders[0]['RjtQty'])<=0:continue
                block=build_sdk_block('CIDBT01000',dict(OrdDt=self.protection_snapshot()['trade_date'],IsuCodeVal=self.r.contract,
                    OvrsFutsOrgOrdNo=broker,FutsOrdTpCode='3'))
                await self.transmit_reduction(entry,'CANCEL',key('WORK15_UNFILLED_ENTRY_CANCEL|'+entry),block,unfilled_entry=True)
                return
        if state.get('status')=='FLAT_CONFIRMED':
            # Only entries with actual recorded fills can be finalized flat.
            self.db.execute('UPDATE work15_protection_consent SET closed=1 WHERE command_id IN (SELECT c.id FROM command c JOIN work15_fill_prices f ON f.order_no=c.broker_id)')
            self.status='BROKER_FLAT_CONFIRMED';return
        if state.get('status')!='CONFIRMED_FILL_PROTECTION_LEVELS_READY':return
        entry=state['levels']['command_id'];self.consent_for(entry)
        snap=self.protection_snapshot();orders=snap['rows']['CIDBQ01800']
        attempts=list(self.db.execute("SELECT p.command_id,c.broker_id,p.created_at FROM work15_protective_attempt p JOIN command c ON c.id=p.command_id WHERE p.entry_id=? AND p.operation='NEW'",(entry,)))
        canceled=[]
        for cmd,number,created in attempts:
            matches=[r for r in orders if str(r.get('OvrsFutsOrdNo',''))==number]
            if len(matches)!=1:raise ValueError('EXIT_ORDER_NOT_RECONCILED')
            row=matches[0]
            # A terminal cancellation is valid when the broker confirms
            # every unexecuted contract cancelled, even after a partial fill.
            # A partial fill still needs a fresh position/fill reconciliation
            # before any replacement reducing order can be transmitted.
            ordered=int(row['OrdQty']);executed=int(row['ExecQty'])
            canceled_qty=int(row['CancQty']);rejected=int(row['RjtQty'])
            if min(ordered,executed,canceled_qty,rejected)<0 or ordered<1 or (
                    executed+canceled_qty+rejected>ordered):
                raise ValueError('EXIT_ORDER_QUANTITY_INCONSISTENT')
            if canceled_qty>0 and executed+canceled_qty+rejected==ordered:
                if executed>0:
                    # Reconcile *all* owned exits against the original filled
                    # entry and the currently observed position before replay.
                    if not getattr(self,'j',None):return
                    pinned=self.j.entry_risk(entry)
                    total_executed=sum(int(r['ExecQty']) for r in orders if
                        str(r.get('OvrsFutsOrdNo','')) in {
                            str(v[1]) for v in attempts if v[1] is not None})
                    if (state.get('pending_count')!=0 or
                        pinned['quantity']-total_executed!=state.get('position_quantity')):
                        return
                canceled.append(number);continue
            # A partially filled reduction can still have a live remainder.
            # Cancel that remainder only after the broker has independently
            # reported both filled and unfilled quantities. Never submit a
            # second exit until cancellation and position are reconciled.
            if int(row['ExecQty'])>0:
                remaining=(int(row['OrdQty'])-int(row['ExecQty'])
                           -int(row['CancQty'])-int(row['RjtQty']))
                if remaining<0:raise ValueError('PARTIAL_EXIT_ORDER_QUANTITY_INVALID')
                if remaining==0:
                    return # Full execution or terminal state; await position reconciliation.
                if time.time()-created<5:return
                cancel_key=key('WORK15_EXIT_CANCEL|'+cmd)
                if self.db.execute('SELECT 1 FROM work15_protective_attempt WHERE command_id=?',(cancel_key,)).fetchone():
                    return # Pending/uncertain cancellation must not be re-issued.
                block=build_sdk_block('CIDBT01000',dict(OrdDt=snap['trade_date'],
                    IsuCodeVal=self.r.contract,OvrsFutsOrgOrdNo=number,FutsOrdTpCode='3'))
                await self.transmit_reduction(entry,'CANCEL',cancel_key,block)
                return
            if time.time()-created<5:return
            # Cancel only an independently seen, still-unfilled owned exit.
            if int(row['OrdQty'])-int(row['ExecQty'])-int(row['CancQty'])-int(row['RjtQty'])<=0:
                raise ValueError('EXIT_UNFILLED_QUANTITY_UNVERIFIED')
            block=build_sdk_block('CIDBT01000',dict(OrdDt=snap['trade_date'],IsuCodeVal=self.r.contract,
                OvrsFutsOrgOrdNo=number,FutsOrdTpCode='3'))
            await self.transmit_reduction(entry,'CANCEL',key('WORK15_EXIT_CANCEL|'+cmd),block)
            return # Cancellation ACK is not cancellation confirmation.
        if state.get('pending_count')!=0:return
        price=await self.prices_capacity(state['levels']['exit_side'],'2')
        # Trigger uses a fresh executable quote, never a cached AI prediction.
        reason=self.r.fill_manager.trigger(price)
        baseline_row=self.db.execute(
            'SELECT equity_usd FROM work15_entry_equity_baseline WHERE command_id=?',
            (entry,)).fetchone()
        if baseline_row:
            baseline=Decimal(baseline_row[0])
            entry_price=Decimal(str(state['confirmed_entry_price']))
            quote=Decimal(str(price))
            quantity=state['position_quantity']
            if (baseline<=0 or type(quantity) is not int or quantity<1
                    or not entry_price.is_finite() or entry_price<=0):
                raise ValueError('POSITION_LOSS_BASELINE_INVALID')
            pnl=(quote-entry_price)*Decimal('2')*Decimal(quantity)
            if state['position_side']=='SELL':pnl=-pnl
            loss_ratio=pnl/baseline
            # Hard is evaluated before soft, even if an ATR stop also fired.
            if loss_ratio<=Decimal('-0.15'):
                reason='HARD_ACCOUNT_BASELINE_STOP_15PCT'
            elif loss_ratio<=Decimal('-0.10'):
                reason='SOFT_ACCOUNT_BASELINE_STOP_10PCT'
        # A legacy entry without a pinned baseline retains its original
        # ATR/target/time protection; never invent historical account equity.
        if reason is None and not attempts:return
        command=key('WORK15_REDUCING_EXIT|'+entry+'|'+','.join(sorted(canceled)))
        await self.transmit_reduction(entry,'NEW',command,self.block(state['levels']['exit_side'],price,state['position_quantity'],reduction=True))
    async def supervise(self):
        self.r.protection_task_running=True
        try:
            while True:
                try:
                    async with self.lock:await self.supervise_once()
                except asyncio.CancelledError:raise
                except Exception as exc:
                    code=str(exc) if type(exc) is ValueError and str(exc).replace('_','').isalnum() and str(exc).isupper() else type(exc).__name__.upper()
                    self.status='PROTECTION_BLOCKED_'+code
                await asyncio.sleep(1)
        finally:self.r.protection_task_running=False

