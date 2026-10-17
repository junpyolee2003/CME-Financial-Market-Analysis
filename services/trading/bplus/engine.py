"""Executable B+ orchestrator: analysis -> confirmation -> selector -> risk -> FAKE.

External execution is impossible in this release, including after opening day.
"""
from datetime import timedelta
from dataclasses import asdict
import json
import sqlite3
from pathlib import Path
from .broker import BPlusFakeBroker
from .policy import portable_decide
from .market import data_blockers,FRAMES
from .technical import features,library_candidates
from .signals import observe,ConfirmationPolicy
from .weekly import governor,WeeklyRule
from .validation import content_hash
from ..data import utc
from threading import RLock

class BPlusEngine:
    def __init__(self,broker,registry,*,fixture=False,risk_fraction=.001,stage1_approved=False,weekly_rule=WeeklyRule()):
        if type(broker) is not BPlusFakeBroker:raise TypeError('EXACT_OFFLINE_FAKE_BROKER_REQUIRED')
        if stage1_approved:raise ValueError('STAGE1_APPROVAL_NOT_AVAILABLE_IN_THIS_RELEASE')
        self.broker=broker;self.registry=json.loads(json.dumps(registry));self.fixture=fixture
        self.risk_fraction=risk_fraction;self.stage1_approved=False;self.weekly_rule=weekly_rule
        self._research_lock=RLock()
        with broker.db() as db:
            defaults={'bplus_strategy_health':{},'bplus_health_seq':0,'bplus_signals':{},'bplus_registry_hash':content_hash(self.registry)}
            for k,v in defaults.items():db.execute('INSERT OR IGNORE INTO paper_state VALUES(?,?)',(k,json.dumps(v)))
            if broker.get(db,'bplus_registry_hash')!=content_hash(self.registry):raise ValueError('PINNED_STRATEGY_REGISTRY_MISMATCH')

    def research_cycle(self, now, history, *, contract='MNQZ26', mode='RESEARCH',
                       news=None, model=None, offline_submit=False, request_id=None):
        """Price research continues when optional Gold/model layers are absent.

        External order permission is always false. Explicit OFFLINE_PAPER may
        use the exact existing FakeBroker sizing, fencing, risk and idempotency.
        The original multi-layer production/QA cycle is not silently unlocked.
        """
        from .integration.runtime import evaluate, ExecutionSafety, bars_payload
        from .policy import size_contracts
        from .w2.storage import StorageBlocked
        now=utc(now);history=tuple(history);b=self.broker
        if offline_submit and (mode!='OFFLINE_PAPER' or not isinstance(request_id,str) or not 1<=len(request_id)<=128):
            raise ValueError('EXPLICIT_OFFLINE_PAPER_REQUEST_ID_REQUIRED')
        input_hash=content_hash({'at':now.isoformat(),'bars':bars_payload(history),
            'contract':contract,'mode':mode,'news':news,'model':model,'offline_submit':offline_submit})
        with self._research_lock:
            safety=ExecutionSafety();storage_error=None
            try:
                if not Path(b.path).is_file():raise StorageBlocked('RESEARCH_LEDGER_MISSING_NO_RECREATE')
                with b.db() as db:
                    b.check_fence(db,now)
                    if offline_submit:
                        db.execute('CREATE TABLE IF NOT EXISTS bplus_research_requests(id TEXT PRIMARY KEY,input_hash TEXT,result TEXT)')
                        old=db.execute('SELECT input_hash,result FROM bplus_research_requests WHERE id=?',(request_id,)).fetchone()
                        if old:
                            if old[0]!=input_hash:raise ValueError('RESEARCH_REQUEST_ID_PAYLOAD_CONFLICT')
                            return json.loads(old[1])
                    integrity=[r[0] for r in db.execute('PRAGMA quick_check')]==['ok']
                snap=b.snapshot();pos=snap['position'];risk=snap['account_risk']
                safety=ExecutionSafety(ledger_integrity=integrity,owner_fence=True,
                    orders_known=not any(o['status'] in ('UNKNOWN','PARTIAL','ACKNOWLEDGED') for o in snap['orders']),
                    position_reconciled=snap['reconciled'] and pos is None,
                    loss_limit_ok=risk['state'] in ('NORMAL','REDUCED') and not snap['state']['halted'] and not snap['cplus_required_after'],
                    protection_ok=not pos or all(lot['protective_oco_active'] for lot in pos['lots']))
            except (OSError,RuntimeError,StorageBlocked,sqlite3.DatabaseError) as exc:
                storage_error=type(exc).__name__
            result=evaluate(history,contract=contract,asof=now.isoformat(),mode=mode,news=news,model=model,safety=safety)
            result['fake_order_status']=None;result['fake_order_quantity']=0;result['storage_error']=storage_error
            if offline_submit and result['offline_fake_order_eligible']:
                proposal=result['proposal']
                with b.db() as db:
                    b.check_fence(db,now)
                    params=b.params(db,snap['equity_usd'],self.risk_fraction,proposal['stop_points'],proposal['target_points'])
                sizing=size_contracts(params)
                result['sizing']=sizing
                if sizing['quantity']>0:
                    result['fake_order_status']=b.submit_bplus(proposal,sizing['quantity'],now,sizing['risk_fraction_applied'])
                    result['fake_order_quantity']=sizing['quantity'] if result['fake_order_status'] in ('ACKNOWLEDGED','UNKNOWN') else 0
                    result['offline_fake_order_eligible']=result['fake_order_status']=='ACKNOWLEDGED'
                else:
                    result['offline_fake_order_eligible']=False
                    result['EXECUTION_SAFETY']['new_order_blockers']+=sizing['blockers']
            # Safety failure isolates this execution path, while preserving the
            # independently computed research result. No empty DB recreation.
            result['state_hash']=content_hash({k:v for k,v in result.items() if k!='state_hash'})
            if storage_error is None:
                try:
                    with b.db() as db:
                        b.check_fence(db,now)
                        b.event(db,'RESEARCH_STATE_TRANSITION',{'state_hash':result['state_hash'],
                            'input_hash':input_hash,'data':result['DATA_HEALTH'],
                            'strategies':result['STRATEGY_READINESS'],
                            'safety':result['EXECUTION_SAFETY'],'mode':mode},now)
                        if offline_submit:db.execute('INSERT INTO bplus_research_requests VALUES(?,?,?)',
                            (request_id,input_hash,json.dumps(result,sort_keys=True,allow_nan=False)))
                except (OSError,RuntimeError,StorageBlocked,sqlite3.DatabaseError) as exc:
                    result['storage_error']=type(exc).__name__;result['offline_fake_order_eligible']=False
            result['external_order_permitted']=False;result['execution_permitted']=False
            result['state_hash']=content_hash({k:v for k,v in result.items() if k!='state_hash'})
            return result
    def cycle(self,now,frames,layers,bridge,*,regime,event_reaction='UNCERTAIN',events=(),early_exit_event=None,fill_bar=None,fill_limit=None,behavior='ACKNOWLEDGED',research_candidates=()):
        now=utc(now);b=self.broker;b.renew(now)
        # Process prior positions, hard exits and execution reconciliation FIRST.
        if fill_bar is not None:b.on_bar(fill_bar,fill_limit=fill_limit)
        if bridge and not bridge.blockers(now):b.on_tick(bridge.mnq_price,now)
        if early_exit_event and bridge and not bridge.blockers(now):
            b.approved_early_exit(early_exit_event,bridge.mnq_price,now)
        snap=b.snapshot();blocks=data_blockers(frames,layers,bridge,now,self.stage1_approved,self.fixture)
        if not snap['reconciled']:blocks.append('BROKER_POSITION_OR_ORDER_MISMATCH')
        if snap['state']['halted']:blocks.append('KILL_SWITCH_ACTIVE')
        if snap['position']:blocks.append('POSITION_ALREADY_EXISTS')
        if any(o['status'] in ('PARTIAL','UNKNOWN','ACKNOWLEDGED') for o in snap['orders']):blocks.append('ORDER_ALREADY_EXISTS_OR_UNKNOWN')
        technical={name:features(frame.bars) for name,frame in frames.items() if frame.bars and not frame.blockers(now)}
        for frame_name,feature_set in technical.items():
            if feature_set.get('status')=='INSUFFICIENT_HISTORY':blocks.append('TECHNICAL_HISTORY_INSUFFICIENT:'+frame_name)
        if not technical.get('1d',{}).get('ma200_available'):blocks.append('DAILY_MA200_INSUFFICIENT')
        run_hash=content_hash({'at':now.isoformat(),'layers':{k:asdict(v) for k,v in layers.items()},'frames':{k:v.data_hash for k,v in frames.items()},'technical':technical})
        after=snap['cplus_required_after']
        if after:
            if now<=utc(after) or blocks or set(technical)!=set(FRAMES):blocks.append('CPLUS_FULL_REANALYSIS_REQUIRED')
            else:
                with b.db() as db:
                    b.check_fence(db,now);b.set(db,'cplus_required_after',None);b.set(db,'cplus_snapshot_hash',run_hash)
                    b.event(db,'CPLUS_ALL_LAYERS_AND_SEVEN_FRAMES',{'snapshot_hash':run_hash,'after_exit':after},now)
        weekly=governor(snap['fills'],now,self.weekly_rule)
        live_registry=self._health_registry(now)
        candidates=[]
        raw=library_candidates(frames['5m'].bars,event_reaction) if '5m' in frames and not blocks else []
        with b.db() as db:
            states=b.get(db,'bplus_signals')
            if '5m' in frames and frames['5m'].bars:
                last=frames['5m'].bars[-1]
                for key,state in list(states.items()):
                    if state.get('status') in ('CONFIRMED','INVALIDATED') and utc(last.close_time)>utc(state['last_at']):
                        inside=last.close<=state['level'] if state['side']=='LONG' else last.close>=state['level']
                        if inside:states.pop(key)
            for release in live_registry:
                if blocks:continue
                matches=[p for p in raw if p['family']==release['family']]
                for key,state in states.items():
                    if key.startswith(release['strategy_id']+':') and state.get('status')=='CONFIRMING' and not any(p['side']==state['side'] for p in matches):
                        matches.append(state['hypothesis'])
                for hypothesis in matches:
                    key=release['strategy_id']+':'+hypothesis['side'];old=states.get(key)
                    bar=frames['5m'].bars[-1];policy=ConfirmationPolicy(**release['confirmation_policy'])
                    # Confirmed/invalid setups must re-arm by returning through the
                    # ORIGINAL frozen boundary before another independent cross.
                    if old and old['status'] in ('CONFIRMED','INVALIDATED'):
                        back_inside=bar.close<=old['level'] if old['side']=='LONG' else bar.close>=old['level']
                        if back_inside and utc(bar.close_time)>utc(old['last_at']):states.pop(key,None)
                        continue
                    setup=old['setup_id'] if old and old['status']!='WATCH' else 'setup-'+content_hash({'strategy':key,'at':bar.close_time.isoformat(),'level':hypothesis['level']})[:24]
                    state=observe(old,bar,old['level'] if old and 'level' in old else hypothesis['level'],hypothesis['side'],hypothesis['atr'],policy,setup,
                                  available_at_utc=frames['5m'].available_at_utc,decision_time_utc=now)
                    if state['status']!='WATCH':state['hypothesis']=old.get('hypothesis',hypothesis) if old else hypothesis
                    states[key]=state
                    if state['status']!='CONFIRMED':continue
                    if after and utc(state['first_at'])<=utc(after):continue
                    if state['last_at']!=bar.close_time.isoformat():continue
                    if release['family']=='EVENT' and event_reaction!='CONFIRMED_SHIFT':continue
                    candidates.append({**release,**hypothesis,'signal_valid':True,'setup_id':setup,'signal_id':state['signal_id'],
                                       'confirmed_at_utc':state['last_at'],'signal_created_at_utc':state['first_at']})
            b.set(db,'bplus_signals',states)
            stop=candidates[0]['stop_points'] if candidates else 1.
            target=candidates[0]['target_points'] if candidates else 1.
            params=b.params(db,snap['equity_usd'],self.risk_fraction,stop,target)
        # Numeric model candidates enter the SAME selector and independent risk
        # path. This boundary cannot grant registry scope or bypass technical
        # confirmation: externally supplied evidence is research-only, always.
        for item in research_candidates:
            if item.get('release_status')!='RESEARCH':raise ValueError('EXTERNAL_CANDIDATE_RESEARCH_ONLY')
            candidates.append({**item,'release_status':'RESEARCH','approval_scope':'RESEARCH_ONLY','gates':{}})
        decision=portable_decide({'fixture':self.fixture,'regime':regime,'candidates':candidates,'data_blockers':blocks,'weekly_urgent':weekly['urgent_evaluation'],'risk':params})
        selected=decision['selection']['selected']
        signal={'side':decision['side'],'quantity':decision['quantity'],'setup_id':selected['setup_id'] if selected else None,
                'signal_id':selected['signal_id'] if selected else None,'stop_price':None,'target_price':None}
        if selected and decision['fake_entry_eligible']:
            entry=bridge.mnq_price;direction=1 if selected['side']=='LONG' else -1
            order={**selected,'contract':bridge.mnq_contract,'entry_reference':entry}
            result=b.submit_bplus(order,decision['quantity'],now,decision['sizing']['risk_fraction_applied'],behavior=behavior)
            decision['fake_order_status']=result
            if result not in ('ACKNOWLEDGED','PARTIAL','FILLED'):decision['fake_entry_eligible']=False
            signal.update(stop_price=entry-direction*__import__('math').ceil(selected['stop_points']/.25)*.25,
                          target_price=entry+direction*__import__('math').floor(selected['target_points']/.25)*.25)
        from .events import calendar
        snapshot={**decision,'decision_id':'bplus-'+content_hash({'run':run_hash,'decision':decision})[:32],
                  'decision_at_utc':now.isoformat(),'contract':bridge.mnq_contract if bridge else None,
                  'signal':signal,'account_risk':snap['account_risk'],'weekly':weekly,'event_reaction':event_reaction,
                  'events':calendar(events,now),'technical':technical,'strategy_health':[{k:r.get(k) for k in ('strategy_id','version','operating_status','release_status')} for r in live_registry],
                  'analysis_context':{'structural_bias':layers['macro'].bias if 'macro' in layers and not layers['macro'].blockers(now,7*86400) else None,'tactical_bias':layers['tactical'].bias if 'tactical' in layers and not layers['tactical'].blockers(now,600) else None,'news_bias':layers['news'].bias if 'news' in layers and not layers['news'].blockers(now,600) else None,'bias_is_profit_probability':False},
                  'layers':{k:{'version':v.version,'data_hash':v.data_hash,'available_at_utc':v.available_at_utc if not v.blockers(now,7*86400 if k=='macro' else 600) else None,'bias':v.bias if not v.blockers(now,7*86400 if k=='macro' else 600) else None,'descriptive_only':v.descriptive_only} for k,v in layers.items()},
                  'cplus':{'required_after':b.snapshot()['cplus_required_after'],'analysis_snapshot_hash':run_hash,'evaluated_components':list(layers)+list(technical)},
                  'provenance':{'stage1_approved':False,'scope':'SYNTHETIC_QA_ONLY' if self.fixture else 'RESEARCH_ONLY',
                                'registry_hash':content_hash(self.registry),'model_probabilities_validated':False},'execution_permitted':False}
        from .schema import validate
        validate(snapshot)
        with b.db() as db:b.set(db,'bplus_last_decision',snapshot);b.event(db,'BPLUS_DECISION',{'decision_id':snapshot['decision_id'],'reason':snapshot['blockers'],'quantity':snapshot['quantity']},now)
        return snapshot

    def _health_registry(self,now):
        """Automatic conservative degradation from new full-trade records only.

        Proposed thresholds are QA policy. No recovery or release promotion here.
        """
        b=self.broker
        with b.db() as db:
            health=b.get(db,'bplus_strategy_health');last_seq=b.get(db,'bplus_health_seq')
            events=[(seq,json.loads(p)) for seq,p in db.execute("SELECT seq,payload FROM paper_events WHERE kind='POSITION_CLOSED' AND seq>? ORDER BY seq",(last_seq,))]
            for seq,event in events:
                last_seq=max(last_seq,seq)
                if not event.get('trade_fully_closed'):continue
                key=str(event.get('strategy_id'));state=health.setdefault(key,{'operating_status':'NORMAL','stops':0,'pnl':[]})
                state['stops']=state['stops']+1 if 'STOP' in event['reason'] else 0
                state['pnl']=(state['pnl']+[event.get('trade_net_pnl_usd') if event.get('trade_net_pnl_usd') is not None else event['net_pnl_usd']])[-20:]
                if state['stops']>=3:state['operating_status']='PAUSED'
                elif state['stops']>=2 and state['operating_status']=='NORMAL':state['operating_status']='REDUCED'
                if len(state['pnl'])==20 and sum(state['pnl'])<0:
                    chain=('NORMAL','REDUCED','PAUSED','RETIRED');i=chain.index(state['operating_status'])
                    state['operating_status']=chain[min(3,i+1)]
            b.set(db,'bplus_strategy_health',health);b.set(db,'bplus_health_seq',last_seq)
            order=('NORMAL','REDUCED','PAUSED','RETIRED')
            return [{**r,'operating_status':max((r['operating_status'],health.get(r['strategy_id'],{}).get('operating_status','NORMAL')),key=order.index)} for r in self.registry]
