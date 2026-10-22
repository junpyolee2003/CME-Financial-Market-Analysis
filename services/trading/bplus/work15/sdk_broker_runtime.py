"""One SDK consumer inside work15-ai; PG remains the only NEW-entry owner.

Reuses the receiver's actual DEMO token through SDK 2.0.6's supported provider.
No login/secret refresh, extra systemd service or competing entry dispatcher.
Private raw account/password blocks are never persisted or returned by HTTP.
"""
from __future__ import annotations
import asyncio, hashlib, importlib, json, os, time, math
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from .ls_broker_command_journal import BrokerCommandJournal
from .ls_broker_tc_recovery import TCReceiptStore
from .shared_demo_token import consume,token_path
from .fill_protection import FillProtection

TRS=('CIDBQ01500','CIDBQ03000','CIDBQ01800','CIDBQ02400')

def asdict(value):
    return value.model_dump(mode='python',exclude_unset=True) if hasattr(value,'model_dump') else value

def page_evidence(pages, *, expected_account_hash, tr=None):
    """Accept narrowly scoped DEMO no-records; keep independent TC and account guards."""
    rows=[];accounts=[];errors=[]
    if not isinstance(pages,list) or not pages:raise ValueError('SDK_PAGES_MISSING')
    for page in pages:
        p=asdict(page)
        if not isinstance(p,dict):raise ValueError('SDK_PAGE_SHAPE_INVALID')
        h=asdict(p.get('header')) or {};b=asdict(p.get('block1')) or {}
        empty_00707=(tr in ('CIDBQ01500','CIDBQ01800','CIDBQ02400')
                     and len(pages)==1 and p.get('status_code')==200
                     and str(p.get('rsp_cd',''))=='00707'
                     and p.get('block2')==[]
                     and not p.get('error_msg')
                     and str(h.get('tr_cont','')).upper()=='N')
        if (p.get('status_code')!=200 or
            (str(p.get('rsp_cd','')) not in ('00000','00001','00136') and not empty_00707)
            or p.get('error_msg') or not isinstance(p.get('block2'),list)):
            errors.append('BROKER_RESPONSE_NOT_AUTHORITATIVE')
        account=str(b.get('AcntNo','')).strip()
        if not account:errors.append('BROKER_ACCOUNT_ECHO_MISSING')
        else:accounts.append(hashlib.sha256(account.encode()).hexdigest())
        rows.extend(asdict(r) for r in p.get('block2',[]) if isinstance(asdict(r),dict))
    last=asdict(pages[-1]);header=asdict(last.get('header')) or {}
    # SDK occurs_complete alone accepts some no-data patterns. Demand success,
    # an actual terminal header, and explicit matching account independently.
    if str(header.get('tr_cont','')).upper()!='N':errors.append('BROKER_PAGES_NOT_TERMINAL')
    if not expected_account_hash:errors.append('EXPECTED_ACCOUNT_HASH_NOT_CONFIGURED')
    if len(accounts)!=len(pages) or any(a!=expected_account_hash for a in accounts):
        errors.append('BROKER_ACCOUNT_SCOPE_UNVERIFIED')
    return rows,sorted(set(errors))

def blocks(contract,date):
    def model(tr,**values):
        m=importlib.import_module(f'programgarden_finance.ls.overseas_futureoption.accno.{tr}.blocks')
        return getattr(m,tr+'InBlock1')(**values)
    filters=dict(IsuCodeVal=contract,OrdStatCode='0',BnsTpCode='0',QryTpCode='1',
                 OrdPtnCode='00',OvrsDrvtFnoTpCode='F')
    return {'CIDBQ01500':model('CIDBQ01500',QryDt='',BalTpCode='2'),
            'CIDBQ03000':model('CIDBQ03000',TrdDt=''),
            'CIDBQ01800':model('CIDBQ01800',OrdDt=date,**filters),
            'CIDBQ02400':model('CIDBQ02400',QrySrtDt=date,QryEndDt=date,ThdayTpCode='0',**filters)}

class SDKBrokerRuntime:
    def __init__(self,root,contract='MNQZ26',*,session_factory=None,entry_active=lambda:False):
        self.root=Path(root);self.contract=contract;self.factory=session_factory
        self.entry_active=entry_active
        self.token_path=token_path(self.root)
        self.journal=None;self.session=None;self.real=None;self.fill_manager=None
        self.snapshot=None;self.tc_counts={k:0 for k in ('TC1','TC2','TC3')};self.tc_ack=False
        self.tc_diagnostic={'callback_count':0,'ack_candidate_count':0,'last_response_code':None,
                            'last_header_tr_type':None,'last_header_tr_cd':None,'last_body_present':None,
                            'sdk_registration_requested':False,'listener_channels':[],
                            'registration_send_state':'NOT_ATTEMPTED','registration_send_error':None}
        self.integrity_fault=False;self.protection_task_running=False;self.paper=None;self.protection_task=None
        self.report={'status':'NOT_CONNECTED','blockers':['BROKER_RUNTIME_NOT_STARTED']}
        self.rest_tc_crosscheck={'status':'NOT_YET_POLLED','execution_permitted':False}
        self.last_poll=0.;self.expected=os.environ.get('WORK15_EXPECTED_ACCOUNT_SHA256','')
        self.shared_token_hash=None;self.connected=False;self.failure_stage='NOT_STARTED'
        self.live_market_at=0.;self.live_market_socket=None;self.socket_connected=False
    def margin_evidence_provider(self):
        """Fixed user-selected MNQZ26 initial margin: USD 4,637 per contract."""
        if self.contract != 'MNQZ26':
            raise ValueError('FIXED_MARGIN_CONTRACT_MISMATCH')
        return {'source':'OPERATOR_APPROVED_LS_HTS_MARGIN_20261020',
                'contract':'MNQZ26','amount_usd':'4637','currency':'USD',
                'basis':'PER_CONTRACT_INITIAL','operator_approved':True}

    def approved_risk_limits_provider(self,candidate):
        """Existing signed DEMO consent and broker-margin-only sizing.

        Keep the signed maximum exposure and verified margin evidence.
        """
        from . import paper_release
        from .dynamic_sizing import StrategyRiskLimits, money, SizingBlocked
        from decimal import Decimal
        if candidate.contract!=self.contract or self.paper is None:
            raise SizingBlocked('RISK_SCOPE_OR_PAPER_RUNTIME_MISMATCH')
        _,approved,_=paper_release.load()
        if (approved['allow_entries'] is not True or
            approved['contract']!=candidate.contract or
            approved['account_sha256']!=self.expected or
            approved['model_release_id']!=candidate.model_release_id or
            approved['model_release_hash']!=candidate.model_release_hash):
            raise SizingBlocked('SIGNED_RISK_RELEASE_MISMATCH')
        # The strategy may size to verified available margin. An optional
        # per-trade loss budget does not limit contracts when absent.
        fees=os.environ.get('WORK15_PAPER_ROUND_TRIP_COST_USD')
        reserve=os.environ.get('WORK15_PAPER_MARGIN_RESERVE_USD')
        if any(v is None or not v.strip() for v in (fees,reserve)):
            raise SizingBlocked('EXPLICIT_PAPER_COST_RESERVE_REQUIRED')
        cost=money(fees,'ROUND_TRIP_COST')
        buffer=money(reserve,'MARGIN_RESERVE')
        return StrategyRiskLimits(
            risk_budget_usd=None,
            stop_distance_points=candidate.stop_points,
            tick_value_per_point_usd=Decimal('2'),
            round_trip_cost_per_contract_usd=cost,
            margin_reserve_usd=buffer,
            max_total_contracts=(None if approved['max_quantity']=='BROKER_MARGIN_MAX' else approved['max_quantity']),
            risk_policy_approved=True)

    def sizing_facts(self, *, available_funds_usd, initial_margin_per_contract_usd,
                     funds_verified=False, margin_verified=False):
        """Private verified account-exposure input to dynamic sizing, no SDK calls.

        Only a trusted in-process broker source should call this. In particular
        CIDBQ03000 EvalAssetAmt is NOT orderable buying power.
        """
        from .ls_sdk_sizing_snapshot import sizing_facts_from_verified_snapshot
        from .dynamic_sizing import SizingBlocked
        if not self.snapshot or not self.snapshot.get('verified'):
            raise SizingBlocked('VERIFIED_BROKER_SNAPSHOT_REQUIRED')
        if not self.last_poll or time.monotonic()-self.last_poll>30:
            raise SizingBlocked('BROKER_SIZING_SNAPSHOT_STALE')
        if self.snapshot.get('trade_date') is None:
            raise SizingBlocked('BROKER_TRADE_DATE_MISSING')
        if self.journal is None or self.journal.state()['kill'] is not False or self.journal.state()['unknown_count']:
            raise SizingBlocked('BROKER_JOURNAL_NOT_CLEAR')
        return sizing_facts_from_verified_snapshot(
            self.snapshot,available_funds_usd=available_funds_usd,
            initial_margin_per_contract_usd=initial_margin_per_contract_usd,
            funds_verified=funds_verified,margin_verified=margin_verified,
            expected_contract=self.contract)

    def sizing_facts_from_ls_balance(self, *, initial_margin_per_contract_usd,
                                     margin_verified=False):
        """Use verified USD orderable funds in existing SDK snapshot, no new TR."""
        from .ls_sdk_sizing_snapshot import verified_usd_orderable_funds
        from .dynamic_sizing import SizingBlocked
        if not self.snapshot or self.snapshot.get('verified') is not True:
            raise SizingBlocked('VERIFIED_BROKER_SNAPSHOT_REQUIRED')
        if not self.last_poll or time.monotonic()-self.last_poll>30:
            raise SizingBlocked('BROKER_SIZING_SNAPSHOT_STALE')
        available=verified_usd_orderable_funds(self.snapshot)
        return self.sizing_facts(
            available_funds_usd=available,
            initial_margin_per_contract_usd=initial_margin_per_contract_usd,
            funds_verified=True,
            margin_verified=margin_verified)

    def sizing_facts_with_margin_evidence(self, *, margin_evidence):
        """Combine existing verified LS USD funds with attested MNQ margin quote.

        This is a private calculation input only; execution gates are unchanged.
        """
        from .ls_margin_evidence import verified_mnq_initial_margin
        from .dynamic_sizing import SizingBlocked
        if not self.snapshot or self.snapshot.get('verified') is not True:
            raise SizingBlocked('VERIFIED_BROKER_SNAPSHOT_REQUIRED')
        if not self.last_poll or time.monotonic()-self.last_poll>30:
            raise SizingBlocked('BROKER_SIZING_SNAPSHOT_STALE')
        margin=verified_mnq_initial_margin(
            margin_evidence,expected_contract=self.contract)
        return self.sizing_facts_from_ls_balance(
            initial_margin_per_contract_usd=margin,margin_verified=True)

    def execution_stream_evidence(self):
        # Historical TC3 reconciliation proves the tested channel capability;
        # current authenticated OVC on the SAME socket proves present delivery.
        # Neither a sent-subscription flag nor history alone opens execution.
        socket=getattr(self.real,'_ws',None)
        current=(socket is not None and socket is self.live_market_socket
                 and 0<=time.monotonic()-self.live_market_at<=20
                 and self.socket_connected
                 and bool(getattr(self.real,'_connected_event',None)
                          and self.real._connected_event.is_set()))
        registered=(self.tc_diagnostic['sdk_registration_requested'] and
                    self.tc_diagnostic['listener_channels']==['TC1','TC2','TC3'])
        comparison=self.rest_tc_crosscheck
        matched=(comparison.get('status')=='TC_BROKER_FILLS_AGREE_RESEARCH_ONLY'
                 and comparison.get('rest_fill_count',0)>0)
        ready=bool(current and registered and not self.integrity_fault
                   and (self.tc_ack or matched))
        return {'ready':ready,'basis':'CURRENT_SOCKET_OVC_AND_RECONCILED_TC3' if ready else 'STREAM_EVIDENCE_INCOMPLETE',
                'current_socket_live_data':bool(current),'historical_rest_tc3_matched':bool(matched),
                'subscription_ack_received':self.tc_ack}
    def awaiting_owned_claim_ack(self,trade_date):
        # PG may receive TC3 before its native order-result HTTP arrives.
        # This is an unresolved claim, NEVER position-ownership proof. Keep
        # dispatch blocked for a bounded interval rather than latch a false
        # unowned-position incident. Unknowns are never retried or auto-cleared.
        if self.paper is None or self.journal.state()['unknown_count']!=1:return False
        rows=list(self.journal.db.execute("SELECT p.command_id,p.claimed_at,s.trade_date FROM work15_protection_consent p JOIN command c ON c.id=p.command_id JOIN work15_command_scope s ON s.command_id=c.id WHERE p.closed=0 AND c.tr='CIDBT00100' AND c.state='UNKNOWN_RECONCILE_REQUIRED'"))
        if len(rows)!=1:return False
        command,at,date=rows[0]
        if date!=trade_date or not 0<=time.time()-at<=30:return False
        try:
            self.paper.consent_for(command)
            plan=self.journal.entry_risk(command)
            return (plan['contract']==self.contract and type(plan['quantity']) is int
                    and plan['quantity']>=1)
        except Exception:return False
    def status(self):
        result=dict(self.report)
        result['tc_counts']=dict(self.tc_counts)
        result['tc_diagnostic']=dict(self.tc_diagnostic)
        result['rest_tc_crosscheck']=dict(self.rest_tc_crosscheck)
        result['entry_execution_owner']=os.environ.get('WORK15_ENTRY_EXECUTION_OWNER','PROGRAMGARDEN')
        # Installed transport is distinct from a release/entry permission.
        result['cloud_entry_order_transport']=(
            result['entry_execution_owner']=='WORK15_VM' and self.paper is not None
            and self.paper.adapter.session is self.session)
        result['vm_entry_dispatch_enabled']=os.environ.get('WORK15_VM_ENTRY_DISPATCH_ENABLED')=='1'
        result['tc_subscription_acknowledged']=self.tc_ack
        result['execution_stream_evidence']=self.execution_stream_evidence()
        # These counters reflect persisted contract-filtered broker events, not
        # an SDK subscription ACK and not a verified execution/exit path.
        result['tc_order_stream_evidence']={
            'contract':self.contract,
            'tc1_persisted':self.tc_counts['TC1'],
            'tc2_persisted':self.tc_counts['TC2'],
            'tc3_persisted':self.tc_counts['TC3'],
            'order_event_delivery_observed':bool(
                self.tc_counts['TC1'] or self.tc_counts['TC2']),
            'both_order_channels_observed':bool(
                self.tc_counts['TC1'] and self.tc_counts['TC2']),
            'fill_event_delivery_observed':bool(self.tc_counts['TC3']),
            'automatic_entry_approved':False,
            'automatic_exit_proven':False}
        # Observer-only ACK-less scenario. SDK flag is an intent, not broker
        # authorization; never change snapshot.verified or execution gates.
        blockers=result.get('blockers',[])
        assumed=(not self.tc_ack and self.real is not None
                 and self.tc_diagnostic['sdk_registration_requested']
                 and self.tc_diagnostic['listener_channels']==['TC1','TC2','TC3'])
        result['tc_ackless_observer_trial']={
            'eligible_from_sdk_registration':bool(assumed),
            'remaining_blockers_if_ack_not_required':[
                x for x in blockers if x!='BROKER_TC_SUBSCRIPTION_ACK_MISSING'],
            'would_remove_only_ack_blocker':bool(assumed and
                blockers==['BROKER_TC_SUBSCRIPTION_ACK_MISSING']),
            'actual_broker_verified':bool(self.snapshot and self.snapshot.get('verified')),
            'execution_permitted':False}
        result['protective_supervisor_running']=self.protection_task_running
        result['protective_dispatch']=self.paper.status if self.paper else 'NOT_CONNECTED'
        result['execution_permitted']=False
        # Human-readable readiness facts; never an implicit permission grant.
        # FastAPI serves this synchronous status route in a worker thread.
        # The broker journal/TC receipt SQLite connections belong to the
        # asynchronous broker owner thread. Read the last published snapshot,
        # never invoke a SQLite-backed provider here.
        protection=result.get('protection',{})
        consent_loaded=False
        consent_reason='NOT_LOADED'
        try:
            from .paper_release import load as load_release
            consent=load_release()[1]
            consent_loaded=(consent['contract']==self.contract and consent['account_sha256']==self.expected)
            consent_reason='MATCHED' if consent_loaded else 'CONTRACT_OR_ACCOUNT_MISMATCH'
        except ValueError as exc:
            # Only publish known, non-secret reason codes; never surface
            # filesystem paths, signatures, or arbitrary exception strings.
            reason=str(exc)
            consent_reason=reason if reason in (
                'USER_APPROVED_DEMO_OPERATING_RELEASE_REQUIRED',
                'PAPER_CONSENT_REQUIRED','PAPER_CONSENT_SIGNATURE_INVALID',
                'PAPER_CONSENT_SCOPE_INVALID','PAPER_CONSENT_TIME_INVALID',
                'PAPER_CONSENT_NOT_CURRENT','PAPER_CONSENT_PRIVATE_FILE_REQUIRED'
            ) else 'RELEASE_UNAVAILABLE'
        except Exception:
            consent_reason='RELEASE_UNAVAILABLE'
        result['protection_preflight']={
            'signed_release_scope':consent_reason,
            'demo_session_bound':bool(self.session and
                getattr(getattr(self.session,'token_manager',None),'paper_trading',None) is True),
            'protective_supervisor_running':bool(self.protection_task_running),
            'snapshot_fresh':bool(self.snapshot and
                self.snapshot.get('verified') and
                0<=time.monotonic()-self.last_poll<=15),
            'event_stream_ready':bool(result['execution_stream_evidence']['ready']),
            # A REST-attested reducing transport can be ready while entry's
            # TC stream remains unproven. Keep both facts separate.
            'reduction_transport_ready':protection.get('exit_transport_ready') is True,
            'reduction_rest_snapshot_fresh':bool(self.snapshot and
                self.snapshot.get('rest_verified') and
                0<=time.monotonic()-self.last_poll<=15),
            # Flat readiness is not authorization to send any order.
            'dispatch_authorized':False,
            'automatic_exit_executed':False}
        result['operational_readiness']={
            'broker_event_transport_observed_historically':bool(
                self.rest_tc_crosscheck.get('status')=='TC_BROKER_FILLS_AGREE_RESEARCH_ONLY'
                and self.rest_tc_crosscheck.get('rest_fill_count',0)>0),
            'current_tc_ack':self.tc_ack,
            'current_broker_snapshot_verified':bool(
                self.snapshot and self.snapshot.get('verified')),
            'no_pending_orders_reported':protection.get('status')=='FLAT_CONFIRMED',
            'protection_dispatch_attested':protection.get('exit_transport_ready') is True,
            'signed_operator_release_loaded':bool(consent_loaded),
            'model_entry_approval_attested':False,
            'entry_deploy_lock_active':os.environ.get('WORK15_ENTRY_DEPLOY_LOCK')=='1',
            'journal_kill_latched':result.get('journal_kill_latched',True),
            'execution_permitted':False}
        result['shared_token_file']=str(self.token_path)
        if self.last_poll and time.monotonic()-self.last_poll>30:
            result.update(status='STALE',blockers=['BROKER_EVIDENCE_STALE'])
        return result
    async def connect(self):
        # Verify a usable receiver token before acquiring the journal owner.
        self.failure_stage='TOKEN_CONSUME'
        self.shared_token_hash=hashlib.sha256(consume(self.token_path)[0].encode()).hexdigest()
        self.failure_stage='JOURNAL_INIT'
        if self.journal is None:
            self.journal=BrokerCommandJournal(self.root/'data/runtime/competition2026/work15_broker_command.sqlite')
            self.fill_manager=FillProtection(self.journal,self.contract)
            self.tc_store=TCReceiptStore(self.journal)
        if self.factory is None:
            from programgarden_finance import LS
            self.factory=LS
        self.failure_stage='SDK_SESSION_FACTORY'
        self.session=self.factory()
        self.failure_stage='SDK_TOKEN_PROVIDER'
        self.session.set_token_provider(provider=lambda **kwargs:consume(self.token_path))
        # Provider branch consumes an existing token; no keys and no OAuth issuance.
        self.failure_stage='SDK_LOGIN'
        ok=await asyncio.wait_for(self.session.async_login(
            appkey=None,appsecretkey=None,paper_trading=True),timeout=10)
        if ok is not True:raise ValueError('SHARED_DEMO_SDK_SESSION_FAILED')
        self.failure_stage='TC_CONNECT'
        await self.connect_tc()
        self.failure_stage='PROTECTOR_INIT'
        from .paper_execution import PaperExecution
        self.paper=PaperExecution(self)
        self.protection_task=asyncio.create_task(self.paper.supervise())
        self.connected=True
        self.failure_stage='BROKER_POLL_PENDING'
        self.report={'status':'CONNECTED_READ_ONLY','blockers':['BROKER_INITIAL_RECONCILIATION_PENDING']}
    async def connect_tc(self):
        self.tc_ack=False
        # These are session-local delivery counters. A reconnect must never
        # reuse earlier callback receipts as proof of the new TC connection.
        self.tc_counts={k:0 for k in ('TC1','TC2','TC3')}
        self.live_market_at=0.;self.live_market_socket=None;self.socket_connected=False
        self.tc_diagnostic.update(callback_count=0,ack_candidate_count=0,last_response_code=None,
                                  last_header_tr_type=None,last_header_tr_cd=None,last_body_present=None,
                                  sdk_registration_requested=False,listener_channels=[],
                                  registration_send_state='NOT_ATTEMPTED',registration_send_error=None)
        self.failure_stage='TC_SESSION_CREATE'
        self.real=self.session.overseas_futureoption().real()
        self.failure_stage='TC_SOCKET_CONNECT'
        await asyncio.wait_for(self.real.connect(),timeout=15)
        self.failure_stage='TC_CALLBACK_REGISTRATION'
        # Finance SDK 2.0.6 RealRequestAbstract._dispatch_to_listener
        # directly schedules coroutine listeners on the event loop. Synchronous
        # listeners are offloaded to a threadpool, where asyncio.create_task
        # would raise RuntimeError (and the SDK suppresses that exception).
        # Register the coroutine handler directly.
        before_registration_tasks=asyncio.all_tasks()
        for channel in self.tc_counts:
            async def receive(response,name=channel):
                try:
                    body=asdict(getattr(response,'body',None)) or {}
                    header=asdict(getattr(response,'header',None)) or {}
                    self.tc_diagnostic['callback_count']+=1
                    self.tc_diagnostic['last_response_code']=str(getattr(response,'rsp_cd',''))[:16]
                    self.tc_diagnostic['last_header_tr_type']=str(header.get('tr_type',''))[:12]
                    self.tc_diagnostic['last_header_tr_cd']=str(header.get('tr_cd',''))[:12]
                    self.tc_diagnostic['last_body_present']=bool(body)
                    if not body:
                        if str(getattr(response,'rsp_cd','')) in ('0','0000','00000'):
                            self.tc_diagnostic['ack_candidate_count']+=1
                            self.tc_ack=True
                        else:raise ValueError('TC_SUBSCRIPTION_NOT_ACKNOWLEDGED')
                        return
                    if str(body.get('is_cd','')).strip()!=self.contract:return
                    if name=='TC3' and body.get('svc_id')!='CH01':return
                    fresh=self.tc_store.capture(name,response)
                    if fresh:self.tc_counts[name]+=1
                    if name=='TC3':self.fill_manager.capture_tc3(body)
                except asyncio.CancelledError:raise
                except Exception:
                    self.journal.latch()
                    self.integrity_fault=True
                    self.report={'status':'BLOCKED','blockers':['BROKER_TC_INTEGRITY_FAILED']}
            getattr(getattr(self.real,channel)(),'on_'+channel.lower()+'_message')(receive)
            self.tc_diagnostic['listener_channels'].append(channel)
        # The SDK schedules the TC account-registration WebSocket send as a
        # background task. Observe its completion, not merely the flag set
        # before scheduling. Do not change SDK sessions, credentials or gates.
        new_tasks=asyncio.all_tasks()-before_registration_tasks
        send_tasks=[t for t in new_tasks
                    if getattr(t.get_coro(),'__name__','')=='send']
        if len(send_tasks)==1:
            self.tc_diagnostic['registration_send_state']='PENDING'
            def account_registration_send_done(task):
                try:
                    task.result()
                except asyncio.CancelledError:
                    self.tc_diagnostic['registration_send_state']='CANCELLED'
                except Exception as exc:
                    self.tc_diagnostic['registration_send_state']='FAILED'
                    self.tc_diagnostic['registration_send_error']=type(exc).__name__
                else:
                    self.tc_diagnostic['registration_send_state']='SENT_NOT_ACKNOWLEDGED'
            send_tasks[0].add_done_callback(account_registration_send_done)
        else:
            # Unable to identify the SDK's background send unambiguously:
            # no claim of successful registration or broker acknowledgement.
            self.tc_diagnostic['registration_send_state']='UNOBSERVED'
        # SDK flag means registration *requested*, not broker ACK. Expose
        # separately; never turn this into tc_ack or trade permission.
        self.tc_diagnostic['sdk_registration_requested']=bool(
            getattr(self.real,'_tc123_connect',False))
        # This is health evidence only, never AI input or an order. Reuse the
        # existing authenticated SDK websocket; no session/worker/login added.
        if hasattr(self.real,'OVC'):
            async def market_health(response):
                try:
                    b=asdict(getattr(response,'body',None)) or {}
                    if str(b.get('symbol','')).strip()!=self.contract:return
                    at=datetime.strptime(str(b['kordate'])+str(b['kortm']),'%Y%m%d%H%M%S').replace(tzinfo=ZoneInfo('Asia/Seoul')).astimezone(timezone.utc)
                    age=(datetime.now(timezone.utc)-at).total_seconds()
                    price=float(b['curpr'])
                    if not 0<=age<=5 or not math.isfinite(price) or price<=0 or price*4!=round(price*4):return
                    self.live_market_socket=getattr(self.real,'_ws',None)
                    self.live_market_at=time.monotonic()
                except (ValueError,TypeError,KeyError):return
            channel=self.real.OVC()
            channel.on_ovc_message(market_health)
            channel.add_ovc_symbols([self.contract.ljust(8)])

    async def poll(self):
        self.failure_stage='POLL_TOKEN_CHECK'
        if self.snapshot:self.snapshot['verified']=False
        shared_hash=hashlib.sha256(consume(self.token_path)[0].encode()).hexdigest()
        if shared_hash!=self.shared_token_hash:
            if await self.session.async_ensure_token(force_refresh=True) is not True:
                raise ValueError('SHARED_DEMO_SDK_TOKEN_REFRESH_FAILED')
            # Existing protector stays alive but cannot dispatch against an
            # unverified snapshot while TC is rebound to the refreshed token.
            self.tc_ack=False
            if self.real is not None:await self.real.close()
            await self.connect_tc()
            self.shared_token_hash=shared_hash
        # Only an already signed operator release may supply account scope.
        # Otherwise require existing local expected-account configuration.
        if not self.expected:
            try:
                from .paper_release import load
                self.expected=load()[1]['account_sha256']
            except (ValueError,OSError):pass
        # Broker trade date comes from the actual quote, not the PC calendar.
        self.failure_stage='BROKER_QUOTE_REQUEST'
        market=self.session.overseas_futureoption().market()
        m=importlib.import_module('programgarden_finance.ls.overseas_futureoption.market.o3105.blocks')
        quote=await asyncio.wait_for(market.o3105(m.O3105InBlock(symbol=self.contract.ljust(8))).req_async(),timeout=10)
        raw=asdict(quote)
        if raw.get('status_code')!=200 or raw.get('rsp_cd')!='00000':raise ValueError('BROKER_QUOTE_FAILED')
        quote=asdict(raw.get('block')) or {}
        from .ovc_primary import validate_master
        now=datetime.now(timezone.utc)
        self.failure_stage='BROKER_MASTER_VALIDATION'
        validate_master(quote,self.contract,now,now,require_entry_window=False)
        self.failure_stage='BROKER_DATE_SCOPE'
        date=str(quote.get('DlDt',''))
        datetime.strptime(date,'%Y%m%d')
        active_dates={date}
        if self.paper:
            active_dates.update(r[0] for r in self.journal.db.execute('SELECT DISTINCT s.trade_date FROM work15_command_scope s JOIN work15_protection_consent p ON p.command_id=s.command_id WHERE p.closed=0'))
        if len(active_dates)>2:raise ValueError('ACTIVE_BROKER_DATE_SCOPE_REQUIRES_REVIEW')
        self.failure_stage='BROKER_REQUEST_BLOCKS'
        calls=blocks(self.contract,date);all_rows={};errors=[];summaries={}
        calls['CIDBQ02400'].QrySrtDt=min(active_dates)
        for tr in TRS:
            self.failure_stage='BROKER_TR_'+tr
            requests=[blocks(self.contract,d)[tr] for d in sorted(active_dates)] if tr=='CIDBQ01800' else [calls[tr]]
            rows=[];reasons=[];pages=[]
            for body in requests:
                request=getattr(self.session.overseas_futureoption().accno(),tr)(body=body)
                if tr=='CIDBQ03000':
                    # SDK 2.0.6: this single-response asset query has req_async()
                    # but does not expose occurs_req_async(). Preserve the
                    # same page_evidence/account-echo checks on its one reply.
                    replies=[await asyncio.wait_for(request.req_async(),timeout=25)]
                else:
                    replies=await asyncio.wait_for(request.occurs_req_async(delay=1,max_pages=10),timeout=25)
                part,issues=page_evidence(replies,expected_account_hash=self.expected,tr=tr)
                rows.extend(part);reasons.extend(issues);pages.extend(replies)
                await asyncio.sleep(1.05)
            ident={'CIDBQ01500':'PosNo','CIDBQ01800':'OvrsFutsOrdNo','CIDBQ02400':'OvrsFutsExecNo'}.get(tr)
            required={
                'CIDBQ01500':{'IsuCodeVal','BnsTpCode','BalQty','PchsPrc','PosNo'},
                'CIDBQ03000':{'CrcyObjCode','EvalAssetAmt'},
                'CIDBQ01800':{'OvrsFutsOrdNo','IsuCodeVal','OrdDt','OrdQty','ExecQty','CancQty','RjtQty'},
                'CIDBQ02400':{'OvrsFutsOrdNo','IsuCodeVal','OrdDt','ExecQty'},
            }[tr]
            if any(not required<=set(r) for r in rows):reasons.append('BROKER_REQUIRED_ROW_FIELDS_NOT_REPORTED')
            if tr=='CIDBQ02400':
                # The all-status detail query can include unfilled orders.
                # They are not executions; zero must actually be reported.
                rows=[r for r in rows if 'ExecQty' in r and r['ExecQty']>0]
                if any('AbrdFutsExecPrc' not in r for r in rows):reasons.append('BROKER_FILL_PRICE_NOT_REPORTED')
            if ident and (any(not str(r.get(ident,'')).strip() for r in rows)
                or len({(str(r.get('OrdDt',r.get('BaseDt',''))),str(r[ident])) for r in rows})!=len(rows)):
                reasons.append('BROKER_ROW_IDENTITIES_NOT_UNIQUE')
            # Diagnostic counterfactual only. A 00707 page with zero rows
            # could mean no records, but MUST NOT certify broker flatness,
            # clear the TC gate, or change the order/position reconciliation.
            hypothesis_00707_empty=(
                tr in ('CIDBQ01500','CIDBQ01800','CIDBQ02400')
                and len(pages)==1 and len(rows)==0
                and getattr(pages[0],'status_code',None)==200
                and str(getattr(pages[0],'rsp_cd',''))=='00707'
                and not getattr(pages[0],'error_msg',None)
                and str((asdict(getattr(pages[0],'header',None)) or {}).get('tr_cont','')).upper()=='N'
            )
            all_rows[tr]=rows;errors.extend(tr+':'+e for e in reasons)
            summaries[tr]={'pages':len(pages),'rows':len(rows),
                'http_status':getattr(pages[-1],'status_code',None) if pages else None,
                'response_code':str(getattr(pages[-1],'rsp_cd',''))[:12] if pages else '',
                # Raw broker messages may contain private identifiers. Expose
                # only a digest and a narrowly allowlisted no-records phrase;
                # neither is sufficient to prove flat or authorize orders.
                'response_message_sha256':hashlib.sha256(
                    str(getattr(pages[-1],'rsp_msg','')).encode()).hexdigest() if pages else None,
                'response_message_length':len(str(getattr(pages[-1],'rsp_msg',''))) if pages else None,
                'response_message_no_records_phrase':(
                    any(k in str(getattr(pages[-1],'rsp_msg','')) for k in
                        ('조회된 내역이 없습니다','조회 내역이 없습니다','조회내역이 없습니다','조회된 자료가 없습니다'))
                    if pages else False),
                'verified':not reasons,
                'diagnostic_00707_as_empty':hypothesis_00707_empty,
                'diagnostic_00707_would_clear_response_code_only':(
                    hypothesis_00707_empty and reasons==['BROKER_RESPONSE_NOT_AUTHORITATIVE']),
                'diagnostic_is_authoritative':False}
        self.failure_stage='BROKER_EVIDENCE_RECONCILE'
        elapsed=(datetime.now(timezone.utc)-now).total_seconds()
        cash=[r for r in all_rows['CIDBQ03000'] if r.get('CrcyObjCode')=='TOT(USD)']
        if not cash:cash=[r for r in all_rows['CIDBQ03000'] if r.get('CrcyObjCode')=='USD']
        if len(cash)!=1 or not math.isfinite(float(cash[0].get('EvalAssetAmt',0))) or float(cash[0].get('EvalAssetAmt',0))<=0:
            errors.append('BROKER_POSITIVE_USD_EQUITY_NOT_REPORTED')
        if elapsed>15:errors.append('BROKER_COLLECTION_WINDOW_TOO_WIDE')
        self.socket_connected=await self.real.is_connected()
        if not self.socket_connected:
            self.tc_ack=False;errors.append('BROKER_TC_SOCKET_DISCONNECTED')
        # Read-only REST-vs-TC execution comparison. Empty on both sides is
        # *not* evidence that the stream delivers events. Never grant ACK,
        # mark snapshot verified, or enable entry from this comparison.
        rest_fills=all_rows['CIDBQ02400']
        # CIDBQ02400 includes zero-quantity status rows. Only actual
        # positive execution rows may count as TC3 stream evidence.
        # The receipt reconciler independently rejects invalid quantities.
        positive_rest_fills=[r for r in rest_fills
                             if isinstance(r.get('ExecQty'),int)
                             and r['ExecQty']>0]
        self.rest_tc_crosscheck=self.tc_store.reconcile_fill_ids(
            rest_fills,broker_read_verified=not any(
                e.startswith('CIDBQ02400:') for e in errors),
            trade_date=date)
        if self.rest_tc_crosscheck.get('status')=='BLOCKED':
            # A REST-observed fill missing from TC is an integrity incident:
            # latch and stop any new entry immediately. Exit attempts remain
            # governed by the existing independent protection consent gate.
            self.integrity_fault=True
            self.journal.latch()
            errors.append('BROKER_REST_TC_FILL_RECONCILIATION_FAILED')
        elif not positive_rest_fills and self.tc_counts['TC3']==0:
            self.rest_tc_crosscheck={
                'status':'NO_EXECUTIONS_OBSERVED_STREAM_UNPROVEN',
                'rest_fill_count':0,'tc3_events_seen_this_session':0,
                'execution_permitted':False}
        else:
            self.rest_tc_crosscheck=dict(self.rest_tc_crosscheck,
                rest_fill_count=len(positive_rest_fills),
                tc3_events_seen_this_session=self.tc_counts['TC3'],
                execution_permitted=False)
        # LS DEMO may omit subscription ACK on an idle account. In that case
        # accept the *read-only REST reconciliation* with a distinct status,
        # never treating SDK's sent flag as an acknowledged live TC stream.
        ackless_rest_observation=(
            not self.tc_ack
            and self.real is not None
            and await self.real.is_connected()
            and self.tc_diagnostic['sdk_registration_requested']
            # A scheduled SDK send alone is insufficient even for ACK-less
            # read-only observation: require its WebSocket send to complete.
            and self.tc_diagnostic.get('registration_send_state')=='SENT_NOT_ACKNOWLEDGED'
            and self.tc_diagnostic['listener_channels']==['TC1','TC2','TC3']
            and self.rest_tc_crosscheck.get('status') in (
                'NO_EXECUTIONS_OBSERVED_STREAM_UNPROVEN',
                'TC_BROKER_FILLS_AGREE_RESEARCH_ONLY')
            and not errors)
        stream_ready=self.execution_stream_evidence()['ready']
        ackless_rest_observation=ackless_rest_observation and not stream_ready
        # Historical persisted TC3 receipts corroborate REST history, but do
        # not attest continuity of the websocket following service restart.
        # Observer-only: snapshot and order/exit dispatch gates stay closed.
        if not stream_ready and not ackless_rest_observation:
            errors.append('BROKER_TC_SUBSCRIPTION_ACK_MISSING')
        if self.integrity_fault:errors.append('BROKER_TC_INTEGRITY_FAULT_LATCHED')
        # A broker position not represented by a recorded, authorized entry
        # cannot safely be managed as our fill. Fail closed, preserve broker
        # rows for operator recovery and forbid new entries.
        unexpected_position=bool(all_rows['CIDBQ01500']) and (
            self.journal.state()['unknown_count']>0 or
            not any(row[0] for row in self.journal.db.execute(
                "SELECT broker_id FROM command WHERE tr='CIDBT00100' AND broker_id IS NOT NULL")))
        if unexpected_position and self.awaiting_owned_claim_ack(date):
            errors.append('OWNED_ENTRY_CLAIM_AWAITING_NATIVE_ORDER_ID')
        elif unexpected_position:
            self.integrity_fault=True
            self.journal.latch()
            errors.append('BROKER_POSITION_WITHOUT_TRACKED_ENTRY')
        remote_orders={(str(r.get('OrdDt','')),str(r.get('OvrsFutsOrdNo',''))) for r in all_rows['CIDBQ01800']}
        for number,scope in self.journal.db.execute("SELECT c.broker_id,s.trade_date FROM command c LEFT JOIN work15_command_scope s ON s.command_id=c.id WHERE c.state='ACK_NOT_FILL' AND c.broker_id IS NOT NULL"):
            if scope is None:errors.append('LEGACY_ACK_DATE_SCOPE_UNKNOWN')
            elif scope in active_dates and (scope,number) not in remote_orders:
                errors.append('ACK_ORDER_NOT_PRESENT_IN_BROKER_HISTORY')
        # Preserve actual private facts in memory only. No account/password echoes.
        self.snapshot={'at':datetime.now(timezone.utc).isoformat(),'collection_started_at':now.isoformat(),'trade_date':date,
                       'rows':all_rows,'quote':quote,'verified':False,
                       'rest_verified':not errors}
        self.last_poll=time.monotonic()
        # Maintain independently observed position/order protection state even
        # without a subscription ACK. This is READ-ONLY reconciliation; it
        # must never make snapshot verified or permit an exit/entry dispatch.
        if not errors:
            self.fill_manager.reconcile(all_rows['CIDBQ01500'],all_rows['CIDBQ01800'],all_rows['CIDBQ02400'])
            if not ackless_rest_observation:
                self.snapshot['verified']=True
        self.failure_stage='BROKER_POLL_COMPLETE'
        self.report={'status':('REST_ONLY_ACKLESS_OBSERVING' if ackless_rest_observation
                               else 'BROKER_EVIDENCE_VERIFIED' if not errors
                               else 'CONNECTED_EVIDENCE_BLOCKED'),
            'blockers':(['BROKER_TC_STREAM_UNPROVEN_ENTRY_BLOCKED'] if ackless_rest_observation else sorted(set(errors))),'tc_stream_unproven':bool(ackless_rest_observation),
            'entry_blocked_by_unproven_tc':bool(ackless_rest_observation),
            'tr_results':summaries,'observed_at':self.snapshot['at'],
            'protection':self.fill_manager.status(),
            'broker_confirmed_managed_order_count':len([1 for number,scope in self.journal.db.execute("SELECT c.broker_id,s.trade_date FROM command c JOIN work15_command_scope s ON s.command_id=c.id WHERE c.state='ACK_NOT_FILL'") if (scope,number) in remote_orders]) if not errors else None,
            'unknown_commands':self.journal.state()['unknown_count'],
            'journal_kill_latched':self.journal.state()['kill']}
    async def run(self):
        try:
            while True:
                retry_delay=5
                try:
                    if not self.connected:await self.connect()
                    await self.poll()
                except asyncio.CancelledError:raise
                except Exception as exc:
                    # Rate-limit and repeatedly rejected-token incidents must
                    # not trigger another full quote/account sweep in 5 seconds.
                    # Keep broker evidence unverified and all entry gates shut.
                    message=str(exc)
                    if ('IGW00201' in message or '호출 거래건수를 초과' in message):
                        retry_delay=120
                    elif ('IGW00121' in message or '유효하지 않은 token' in message
                          or '600초 안에 3회' in message):
                        retry_delay=600
                    code=str(exc) if type(exc) is ValueError and str(exc).replace('_','').isalnum() and str(exc).isupper() else type(exc).__name__.upper()
                    self.report={'status':'BLOCKED','blockers':['BROKER_RUNTIME_'+code],
                                 'failure_stage':self.failure_stage, 'error_class':type(exc).__name__}
                    if not self.connected:
                        # A failed login/socket subscription must not leave a
                        # half-initialized session that subsequent polls reuse.
                        if self.real is not None:
                            try:await self.real.close()
                            except Exception:pass
                        self.real=None;self.session=None;self.tc_ack=False
                    # Never refresh OAuth, transmit orders, or reset a circuit on a read failure.
                await asyncio.sleep(retry_delay)
        finally:
            if self.protection_task:
                self.protection_task.cancel()
                try:await self.protection_task
                except asyncio.CancelledError:pass
            if self.real is not None:await self.real.close()
            if self.journal is not None:self.journal.close()

    def record_pg_ack(self,command_id,result):
        if self.journal is None:raise ValueError('BROKER_OWNER_NOT_CONNECTED')
        rows=result if isinstance(result,list) else [result]
        if len(rows)!=1 or not isinstance(rows[0],dict):raise ValueError('SINGLE_ORDER_RESULT_REQUIRED')
        row=rows[0]
        if row.get('status') not in ('accepted','submitted') or not row.get('order_id'):
            self.journal.latch();raise ValueError('PG_ORDER_OUTCOME_RECONCILIATION_REQUIRED')
        old=self.journal.db.execute('SELECT state,broker_id FROM command WHERE id=?',(command_id,)).fetchone()
        if old==('ACK_NOT_FILL',str(row['order_id'])):
            return {'status':'BROKER_ACK_NOT_FILL','duplicate':True,'execution_permitted':False}
        if old and old[0]=='ACK_NOT_FILL':
            self.journal.latch();raise ValueError('PG_ORDER_ID_CONFLICT')
        self.journal.record_reply(command_id,str(row['order_id']))
        return {'status':'BROKER_ACK_NOT_FILL','execution_permitted':False}

