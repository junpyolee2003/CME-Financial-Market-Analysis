"""Authenticated external Python inference service. No order/account endpoints."""
from pathlib import Path
from datetime import datetime, timezone
import argparse,os,json,secrets,threading,time,asyncio,hashlib,logging
from contextlib import asynccontextmanager,suppress
import numpy as np,pandas as pd
from fastapi import FastAPI,Request,HTTPException
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from .inference import FrozenModels
from .ledger import Ledger,digest
from .features import utc,validate_observation,shadow_frame
from .fake_broker import FakeBroker
from .artifacts import safe_json
from .contracts import InferRequest,JournalRequest,ObservationBatch,SafeResponse
from .pg_control_lease import ProgramGardenControl,ControlRejected
from .research_order_bridge import OrderCandidate,ResearchSignalBlocked
from .signal_contract import hold_signal,candidate_signal
from .model_releases import ModelReleaseRegistry
from .ls_broker_command_journal import JournalBlocked
from .ls_live_admission import LiveAdmissionBlocked
from .cloud_order_loop import TradingLoopBlocked
from .canonical_trading_policy import CanonicalPolicyBlocked
from .dynamic_sizing import SizingBlocked

def binary_model_direction(prediction, task):
    """Choose LONG/SHORT from an actual frozen-model score, independently of trade gates.

    Never synthesize a direction when model output is absent or non-finite.
    The selected net model compares learned long/short expected net returns;
    direction/meta models use the learned direction probability.
    """
    p = np.asarray(prediction, dtype=float)
    columns = {'net': (0, 1), 'triple': (4, 5),
               'direction': (2, None), 'meta': (2, None)}
    if task not in columns or p.ndim != 2 or p.shape[0] < 1:
        raise ValueError('BINARY_MODEL_INPUT_INVALID')
    long_col, short_col = columns[task]
    if p.shape[1] <= max(long_col, short_col if short_col is not None else 0):
        raise ValueError('BINARY_MODEL_SCORE_MISSING')
    lhs = float(p[-1, long_col])
    rhs = float(p[-1, short_col]) if short_col is not None else 0.5
    if not np.isfinite([lhs, rhs]).all():
        raise ValueError('BINARY_MODEL_SCORE_NONFINITE')
    return 'LONG' if lhs >= rhs else 'SHORT'


def create_app(assets,db,token,mode='SHADOW',case_id=None,contract='MNQZ26'):
    if not token or len(token)<32:raise ValueError('SERVICE_TOKEN_AT_LEAST_32_CHARACTERS_REQUIRED')
    registry_path=os.environ.get('WORK15_MODEL_RELEASE_REGISTRY')
    registry=ModelReleaseRegistry(registry_path) if registry_path else None
    release=registry.current() if registry else None
    models=FrozenModels(release.assets if release else assets);ledger=Ledger(db);fake=FakeBroker(ledger);lock=threading.RLock();boot=time.monotonic()
    control=ProgramGardenControl(Path(db).parent/'work15_pg_control.sqlite')
    if mode not in ['SHADOW','REPLAY']:raise ValueError('EXPLICIT_MODE_REQUIRED')
    case_id=release.case_id if release else (case_id or 'w14_2025H2_linear_P_h240_net_selected')
    release_id=release.release_id if release else 'legacy'
    release_hash=release.manifest_sha256 if release else digest(models.manifest)
    if case_id not in models.cases:raise ValueError('UNKNOWN_CASE_ID')
    startup_prediction=models.predict(case_id,models.frame_for(case_id,1))
    startup_error=float(abs(startup_prediction[0]-np.array(models.cases[case_id]['expected'][0])).max())
    if not np.isfinite(startup_error) or startup_error>=1e-10:raise ValueError('STARTUP_MODEL_SELF_TEST_FAILED')
    app=FastAPI(title='Work15 frozen model research service',version='1.0.0');app.state.models=models;app.state.ledger=ledger;app.state.auto_ticks=0;app.state.auto_status='NOT_STARTED';app.state.order_pipeline_status='NOT_STARTED';app.state.order_pipeline_candidate_id=None;app.state.order_pipeline_ticks=0
    app.state.model_release_id=release_id;app.state.model_release_status='ACTIVE'
    app.state.broker_runtime=None;app.state.last_shadow_blockers=[];app.state.configured_contract=contract
    def refresh_model_release():
        # Called only under the existing inference lock. No SDK, PG edits,
        # journal reset or protection reset is involved in a model swap.
        nonlocal models,case_id,release_id,release_hash
        if registry is None:return True
        try:
            ref=registry.current()
            if ref is None:
                if release_id!='legacy':raise ValueError('ACTIVE_RELEASE_MISSING')
                return True
            if ref.release_id==release_id and ref.manifest_sha256==release_hash:
                app.state.model_release_status='ACTIVE';return True
            trial=FrozenModels(ref.assets)
            if ref.case_id not in trial.cases:raise ValueError('RELEASE_CASE_MISSING')
            prediction=trial.predict(ref.case_id,trial.frame_for(ref.case_id,1))
            error=float(abs(prediction[0]-np.array(trial.cases[ref.case_id]['expected'][0])).max())
            if not np.isfinite(error) or error>=1e-10:raise ValueError('RELEASE_SELF_TEST_FAILED')
            models,case_id,release_id,release_hash=trial,ref.case_id,ref.release_id,ref.manifest_sha256
            app.state.models=models;app.state.model_release_id=release_id
            app.state.model_release_status='ACTIVE';return True
        except Exception:
            # Keep the old object available for inspection, but publish no
            # new inference/candidate until a valid release is restored.
            app.state.model_release_status='REJECTED_HOLD';return False
    def now():return pd.Timestamp.now(tz='UTC')
    def envelope(payload):
        # Policy keys can occur in HOLD payloads. Merge first, then enforce
        # server-owned policy; duplicate kwargs must never trip the journal.
        t=now();out=dict(payload)
        out.update(schema_version='work15.http.v1',generated_at=t.isoformat(),valid_until=(t+pd.Timedelta(seconds=30)).isoformat(),approved_strategies=0,execution_permitted=False,operational_side='HOLD',operational_quantity=0)
        return out
    @app.exception_handler(RequestValidationError)
    async def validation_error(request,exc):return JSONResponse(envelope(dict(status='BLOCKED',blockers=['INVALID_REQUEST_SCHEMA'])),status_code=422)
    @app.middleware('http')
    async def auth(req,call_next):
        started=time.monotonic()
        def audited(response):
            # Bounded route/status evidence only. Never log credentials, query
            # strings, client/account identifiers, request or response bodies.
            routes={'/health','/v1/control/start','/v1/control/heartbeat',
                '/v1/control/status','/v1/control/stop','/v1/programgarden/signal',
                '/v1/programgarden/diagnostics','/v1/programgarden/entry/claim',
                '/v1/programgarden/entry/execute','/v1/programgarden/execution-status',
                '/v1/programgarden/order-result','/v1/programgarden/broker-event',
                '/v1/programgarden/broker-events','/v1/broker/status',
                '/v1/broker/orderable','/v1/operations/status',
                '/v1/research/four-family','/v1/observations'}
            route=req.url.path if req.url.path in routes else 'OTHER'
            method=req.method if req.method in ('GET','POST') else 'OTHER'
            # uvicorn.error already has the running service's journal handler;
            # the default uvicorn access logger remains disabled.
            logging.getLogger('uvicorn.error').info(
                'WORK15_HTTP method=%s path=%s status=%s duration_ms=%s',
                method,route,response.status_code,
                max(0,int((time.monotonic()-started)*1000)))
            return response
        value=req.headers.get('authorization','')
        if not secrets.compare_digest(value,'Bearer '+token):return audited(JSONResponse(envelope(dict(status='BLOCKED',blockers=['AUTHENTICATION_REQUIRED'])),status_code=401))
        length=req.headers.get('content-length')
        if length and int(length)>2_000_000:return audited(JSONResponse(envelope(dict(status='BLOCKED',blockers=['REQUEST_TOO_LARGE'])),status_code=413))
        try:return audited(await call_next(req))
        except Exception:
            ledger.trip('INTERNAL_SERVICE_ERROR');return audited(JSONResponse(envelope(dict(status='BLOCKED',blockers=['INTERNAL_SERVICE_ERROR'])),status_code=503))
    @app.get('/health',response_model=SafeResponse)
    def health():return envelope(dict(status='READY' if not ledger.circuit() else 'BLOCKED',ready=not bool(ledger.circuit()),mode=mode,case_id=case_id,uptime_seconds=time.monotonic()-boot,circuit=ledger.circuit(),journal=ledger.verify(),model_manifest_hash=digest(models.manifest),auto_shadow_enabled=mode=='SHADOW',auto_shadow_ticks=app.state.auto_ticks,auto_shadow_status=app.state.auto_status,real_orders=0))
    # The direction API never invokes a broker, order candidate or order gate.
    from .direction_cache import load as load_direction, save as save_direction
    direction_cache_path=Path(db).parent/'work15_last_valid_direction.json'
    app.state.direction_last_seen=None
    app.state.direction_status='WAITING_FOR_REAL_INPUTS'

    def live_four_family_direction():
        """Current four-model inference, or the last genuinely inferred vote.

        Saved decisions retain their original decision_at and computed_at.
        On an input gap return STALE_LAST_VALID, not a newly minted signal.
        """
        from .four_family_live import resolve_cases,predict_four_families
        unavailable=dict(model_direction=None,model_direction_status='UNAVAILABLE',
            direction_signal='HOLD',four_family_live_ready=False)
        cached=load_direction(direction_cache_path,model_hash=release_hash,contract=contract)
        if mode!='SHADOW':
            return dict(unavailable,blockers=['DIRECTION_MODE_UNAVAILABLE'])
        blocker=[]
        try:
            cases=resolve_cases(models.cases)
            observations=ledger.rows('obs:')
            at=now()
            frames={}
            for family,cid in cases.items():
                frame,issues=shadow_frame(observations,at,models.cases[cid],contract)
                if issues:
                    blocker=[family+':'+x for x in issues]
                    break
                frames[family]=frame
            if not blocker:
                decision_time=frames['P'].index[-1].isoformat()
                if cached and cached['model_time']==decision_time:
                    return dict(cached,status='DIRECTION_AVAILABLE',ready=True,
                                prediction_fresh=True,source='LAST_COMPUTED_SAME_BAR',
                                four_family_live_ready=True)
                result=predict_four_families(models,frames)
                if result.get('model_direction') not in ('LONG','SHORT') or result.get('execution_permitted') is not False:
                    blocker=['INFERENCE_RESULT_INVALID']
                else:
                    computed=now().isoformat()
                    record=dict(result,model_time=result['decision_at'],computed_at=computed,
                        contract=contract,model_hash=release_hash,
                        four_family_live_ready=True)
                    save_direction(direction_cache_path,record)
                    app.state.direction_status='DIRECTION_UPDATED'
                    app.state.direction_last_seen=decision_time
                    return dict(record,status='DIRECTION_AVAILABLE',ready=True,
                                prediction_fresh=True,source='NEW_MODEL_INFERENCE')
        except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError) as exc:
            blocker=['FOUR_FAMILY_INPUT_OR_MODEL_ERROR:'+type(exc).__name__]
        # Off-session reference direction: use the last actual MNQ price bar,
        # already-received news near that bar, and the most recently received
        # macro releases. This is NOT a historical as-of forecast and is NEVER
        # marked as a fresh tradable signal. Do not save to the live cache.
        if not cached and mode=='SHADOW' and blocker:
            try:
                reference_frames={}
                for family,cid in cases.items():
                    frame,issues=shadow_frame(observations,at,models.cases[cid],
                                              contract,reference_only=True)
                    if issues:
                        reference_frames={}
                        break
                    reference_frames[family]=frame
                if len(reference_frames)==4:
                    reference_time=reference_frames['P'].index[-1].isoformat()
                    ref_saved=getattr(app.state,'last_reference_direction',None)
                    if not ref_saved or ref_saved.get('model_time')!=reference_time:
                        estimate=predict_four_families(models,reference_frames)
                        if estimate.get('model_direction') in ('LONG','SHORT'):
                            ref_saved=dict(estimate,model_time=reference_time,
                                computed_at=now().isoformat(),
                                macro_asof=at.isoformat(),
                                model_direction_status='REFERENCE_ONLY_NONCAUSAL',
                                reference_only=True)
                            app.state.last_reference_direction=ref_saved
                    if ref_saved and ref_saved.get('model_direction') in ('LONG','SHORT'):
                        return dict(ref_saved,status='DIRECTION_REFERENCE',
                            ready=False,prediction_fresh=False,
                            source='OFF_SESSION_MIXED_ASOF_REFERENCE',
                            four_family_live_ready=False,blockers=blocker)
            except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError):
                pass
        if cached:
            return dict(cached,status='DIRECTION_CACHED',ready=True,
                        prediction_fresh=False,source='LAST_VALID_MODEL_DIRECTION',
                        model_direction_status='LAST_VALID_DIRECTION_STALE',
                        blockers=blocker, four_family_live_ready=False)
        return dict(unavailable,status='DIRECTION_UNAVAILABLE',ready=False,blockers=blocker)

    @app.get('/v1/programgarden/direction',response_model=SafeResponse)
    def programgarden_direction_only():
        """Authenticated signal-only API; never touches order/broker state."""
        with lock:
            return envelope(live_four_family_direction())

    @app.get('/v1/research/four-family/live',response_model=SafeResponse)
    def four_family_live_status():
        with lock:
            return envelope(dict(status='FOUR_FAMILY_LIVE_RESEARCH',
                ready=False,**live_four_family_direction(),real_orders=0))

    @app.get('/v1/research/four-family',response_model=SafeResponse)
    def four_family_research_status():
        # Read-only, independently published research. Never promote this
        # experimental file to a SHADOW inference or broker order candidate.
        file_path=Path(os.environ.get('WORK15_FOUR_FAMILY_RESEARCH_PATH',
            '/var/lib/work15/four_family_research_latest.json'))
        try:
            data=json.loads(file_path.read_text(encoding='utf-8'))
            if (data.get('event')!='WORK15_FOUR_FAMILY_RESEARCH_PUBLICATION'
                or data.get('execution_permitted') is not False
                or data.get('order_intent_created') is not False):
                raise ValueError('INVALID_RESEARCH_PUBLICATION')
            handoff=data.get('handoff',{})
            if (handoff.get('pg_signal')!=hold_signal(contract)
                or handoff.get('execution_permitted') is not False
                or handoff.get('price_source')!='LS_DEMO_O3103_ONLY'):
                raise ValueError('INVALID_RESEARCH_HANDOFF')
            decision_at=pd.Timestamp(data['decision_at_utc'])
            if decision_at.tzinfo is None:raise ValueError('NAIVE_DECISION_AT')
            age=(now()-decision_at.tz_convert('UTC')).total_seconds()
            # A stopped timer or stale observation is never a current signal.
            freshness='CURRENT' if 0<=age<=1800 else 'STALE_RESEARCH'
            return envelope(dict(status='FOUR_FAMILY_RESEARCH',ready=False,
                analysis_complete=data.get('analysis_complete') is True,
                research_freshness=freshness,
                research_decision_at=data.get('decision_at_utc'),
                research_age_seconds=round(age,1),
                four_family_comparison=data.get('comparison',{}),
                research_consensus_direction=data.get('research_consensus_direction','HOLD'),
                programgarden_research_handoff=handoff,
                pg_signal=hold_signal(contract),real_orders=0))
        except (OSError,ValueError,TypeError,KeyError):
            return envelope(dict(status='FOUR_FAMILY_RESEARCH_UNAVAILABLE',
                ready=False,pg_signal=hold_signal(contract),
                analysis_complete=False,real_orders=0))
    @app.get('/v1/control/status')
    def control_status():
        return envelope(dict(status='CONTROL_STATUS', control=control.status(), real_orders=0))
    @app.post('/v1/control/start')
    async def control_start(request:Request):
        # Explicit authenticated ProgramGarden call; NO broker enabling here.
        try:
            body=await request.json()
            if not isinstance(body,dict) or set(body)!={'workflow_id'}:
                raise ControlRejected('CONTROL_START_FIELDS_INVALID')
            state=control.start_or_renew(body['workflow_id'])
            return envelope(dict(status='CONTROL_LEASE_CREATED',control=state,real_orders=0))
        except (ControlRejected,TypeError,ValueError):
            return JSONResponse(envelope(dict(status='BLOCKED',blockers=['CONTROL_START_REJECTED'])),status_code=409)
    @app.post('/v1/control/heartbeat')
    async def control_heartbeat(request:Request):
        try:
            body=await request.json()
            if not isinstance(body,dict) or set(body)!={'workflow_id','generation'}:
                raise ControlRejected('CONTROL_HEARTBEAT_FIELDS_INVALID')
            state=control.start_or_renew(body['workflow_id'],body['generation'])
            return envelope(dict(status='CONTROL_LEASE_RENEWED',control=state,real_orders=0))
        except (ControlRejected,TypeError,ValueError):
            return JSONResponse(envelope(dict(status='BLOCKED',blockers=['CONTROL_HEARTBEAT_REJECTED'])),status_code=409)
    @app.post('/v1/control/stop')
    async def control_stop(request:Request):
        try:
            body=await request.json()
            if not isinstance(body,dict) or set(body)!={'workflow_id','generation'}:
                raise ControlRejected('CONTROL_STOP_FIELDS_INVALID')
            state=control.stop(body['workflow_id'],body['generation'])
            return envelope(dict(status='CONTROL_STOPPED',control=state,real_orders=0))
        except (ControlRejected,TypeError,ValueError):
            return JSONResponse(envelope(dict(status='BLOCKED',blockers=['CONTROL_STOP_REJECTED'])),status_code=409)
    @app.post('/v1/observations',response_model=SafeResponse)
    def observations(body:ObservationBatch):
        body=body.model_dump()
        if body.get('execution_permitted') is not False:raise HTTPException(422,'EXECUTION_POLICY_FALSE_REQUIRED')
        with lock:
            accepted=[]
            for row in body.get('observations',[]):
                try:key,r=validate_observation(row,now())
                except Exception as e:return envelope(dict(status='BLOCKED',blockers=[str(e)],accepted=accepted))
                if r['kind']=='bar' and r['contract']!=contract:return envelope(dict(status='BLOCKED',blockers=['CONFIGURED_CONTRACT_MISMATCH'],accepted=accepted))
                receipt=ledger.append('obs:'+key,'SHADOW_OBSERVATION',r);accepted.append(receipt)
                if r['kind']=='bar':fake.bar(digest(r),r)
            return envelope(dict(status='OBSERVATIONS_STORED',accepted=accepted,real_orders=0))
    def snapshot_payload():
        if not refresh_model_release():return dict(status='BLOCKED',ready=False,blockers=['MODEL_RELEASE_REJECTED'],mode=mode,event_id=None)
        if ledger.circuit():return dict(status='BLOCKED',ready=False,blockers=['CIRCUIT_OPEN'],mode=mode,event_id=None)
        c=models.cases[case_id]
        if mode=='REPLAY':
            x=models.frame_for(case_id,1);at=x.index[0].isoformat();source=dict(kind='HISTORICAL_GOLDEN_REPLAY',actual_mnq=False,independent=False)
        else:
            x,blockers=shadow_frame(ledger.rows('obs:'),now(),c,contract)
            if blockers:return dict(status='BLOCKED',ready=False,blockers=blockers,mode=mode,event_id=None)
            at=x.index[0].isoformat();source=dict(kind='LS_DEMO_SHADOW_RECEIPT',actual_mnq=True,contract=x.attrs['contract'],last_completed_bar_at=x.attrs['last_completed_bar_at'],independent=False,input_coverage=x.attrs.get('input_coverage',{}))
        values=safe_json(x.iloc[0].to_dict());event_id=digest(dict(case=case_id,at=at,values=values,mode=mode,model_release_id=release_id,model_release_hash=release_hash))
        payload=dict(event_id=event_id,case_id=case_id,at=at,values=values,source=source,mode=mode,model_release_id=release_id,model_release_hash=release_hash)
        ledger.append('snapshot:'+event_id,mode,payload)
        return dict(status='DATA_READY',ready=True,event_id=event_id,case_id=case_id,decision_at=at,source=source,mode=mode,feature_hash=digest(values))
    @app.get('/v1/snapshot',response_model=SafeResponse)
    def snapshot():
        with lock:return envelope(snapshot_payload())
    @app.post('/v1/infer',response_model=SafeResponse)
    def infer(body:InferRequest):
        body=body.model_dump()
        if body.get('execution_permitted') is not False:raise HTTPException(422,'EXECUTION_POLICY_FALSE_REQUIRED')
        with lock:
            if not refresh_model_release():return envelope(dict(status='BLOCKED',ready=False,blockers=['MODEL_RELEASE_REJECTED']))
            if ledger.circuit():return envelope(dict(status='BLOCKED',blockers=['CIRCUIT_OPEN'],ready=False))
            row=ledger.get('snapshot:'+str(body.get('event_id','')))
            if not row:return envelope(dict(status='BLOCKED',ready=False,blockers=['UNKNOWN_SERVER_SNAPSHOT']))
            snap=row['payload']
            if snap.get('model_release_id')!=release_id or snap.get('model_release_hash')!=release_hash:return envelope(dict(status='BLOCKED',ready=False,blockers=['MODEL_RELEASE_CHANGED_BEFORE_INFER']))
            if snap['mode']!=mode:return envelope(dict(status='BLOCKED',ready=False,blockers=['MODE_MISMATCH']))
            if mode=='SHADOW' and (now()-utc(snap['source']['last_completed_bar_at'])).total_seconds()>120:return envelope(dict(status='BLOCKED',ready=False,blockers=['STALE_MNQ_DATA']))
            event_id=snap['event_id'];key='infer:'+event_id;old=ledger.get(key)
            if old:return envelope(dict(status='INFERRED',ready=True,inference_id=event_id,result=old['payload'],duplicate=True))
            try:
                x=pd.DataFrame([snap['values']],index=pd.DatetimeIndex([utc(snap['at'])]))
                if 'daily_available_at' in x:x['daily_available_at']=pd.to_datetime(x.daily_available_at,utc=True)
                p=models.predict(snap['case_id'],x)
                if not np.isfinite(p).all():raise ValueError('NONFINITE_MODEL_RESPONSE')
                relevant=[dict(path=k,sha256=models.files[k]['sha256']) for k in models.models if ('/'+models.cases[case_id]['fold']+'/') in k]
                result=dict(case_id=case_id,decision_at=snap['at'],mode=mode,prediction=p[0].tolist(),model_direction=binary_model_direction(p,models.cases[case_id]['task']),research_signal=models.signal(case_id,x,p),source=snap['source'],feature_hash=digest(snap['values']),model_version='Work13/14_FROZEN_WFO',model_release_id=release_id,model_release_hash=release_hash,model_hashes=relevant,approved_strategies=0,execution_permitted=False,operational_side='HOLD',operational_quantity=0)
                ledger.append(key,mode,result)
                return envelope(dict(status='INFERRED',ready=True,inference_id=event_id,result=result,duplicate=False))
            except Exception as e:
                ledger.trip(type(e).__name__);return envelope(dict(status='BLOCKED',ready=False,blockers=['MODEL_INFERENCE_FAILED',type(e).__name__]))
    @app.post('/v1/journal',response_model=SafeResponse)
    def journal(body:JournalRequest):
        body=body.model_dump()
        if body.get('execution_permitted') is not False:raise HTTPException(422,'EXECUTION_POLICY_FALSE_REQUIRED')
        with lock:
            row=ledger.get('infer:'+str(body.get('inference_id','')))
            if not row:return envelope(dict(status='BLOCKED',blockers=['UNKNOWN_INFERENCE']))
            if ledger.circuit():return envelope(dict(status='BLOCKED',blockers=['CIRCUIT_OPEN']))
            r=row['payload']
            if mode=='SHADOW' and (now()-utc(r['source']['last_completed_bar_at'])).total_seconds()>120:return envelope(dict(status='BLOCKED',blockers=['STALE_MNQ_DATA']))
            receipt=ledger.append('forward:'+str(body['inference_id']),mode,r)
            if mode=='SHADOW':fake.signal(body['inference_id'],r['research_signal'],r['source']['contract'],r['decision_at'])
            return envelope(dict(status='JOURNALED',namespace=mode,receipt=receipt,real_orders=0,fake_broker_state=fake.state()))
    @app.get('/v1/operations/status')
    def operational_pipeline_status():
        # Read-only truthful runtime report; no credentials, LS account calls,
        # broker orders or implicit promotion of research to executable data.
        with lock:
            last_bars=[x for x in ledger.rows('obs:') if x.get('kind')=='bar' and x.get('contract')==contract]
            latest_bar=last_bars[-1] if last_bars else None
            data_present=latest_bar is not None
            latest_bar_age_seconds=None
            if latest_bar is not None:
                try:latest_bar_age_seconds=(now()-utc(latest_bar['start_at'])).total_seconds()-60
                except Exception:latest_bar_age_seconds=None
            data_fresh=latest_bar_age_seconds is not None and 0<=latest_bar_age_seconds<=120
            control_state=control.status()
            blockers=[]
            if not control_state['workflow_active']:
                blockers.append('PG_LEASE_INACTIVE')
            if not data_present:
                blockers.append('NO_ACCEPTED_PRODUCTION_MNQ_BARS')
            elif not data_fresh:
                blockers.append('ACCEPTED_MNQ_BARS_STALE')
            if ledger.circuit():
                blockers.append('RESEARCH_CIRCUIT_OPEN')
            # These are not optional: the deployed work15-ai module contains
            # no live broker SDK session, authority provider or exit manager.
            runtime=app.state.broker_runtime
            broker=runtime.status() if runtime else {'status':'NOT_CONNECTED','blockers':[]}
            if broker['status']!='BROKER_EVIDENCE_VERIFIED':
                blockers.append('BROKER_EVIDENCE_PROVIDER_NOT_CONNECTED' if not runtime else 'BROKER_EVIDENCE_NOT_VERIFIED')
            protection=broker.get('protection',{})
            if not broker.get('protective_supervisor_running'):
                blockers.append('PROTECTIVE_EXIT_EXECUTOR_NOT_CONNECTED')
            elif broker['status']!='BROKER_EVIDENCE_VERIFIED':
                blockers.append('PROTECTIVE_EXIT_AWAITING_BROKER_EVIDENCE')
            if os.environ.get('WORK15_ENTRY_DEPLOY_LOCK')=='1':blockers.append('ENTRY_DEPLOY_LOCK_ACTIVE')
            if runtime:
                try:
                    from .paper_release import load as load_paper_release
                    consent=load_paper_release()[1]
                    if consent['entry_owner']!=os.environ.get('WORK15_ENTRY_EXECUTION_OWNER','PROGRAMGARDEN'):
                        blockers.append('SIGNED_ENTRY_OWNER_MISMATCH')
                    if (not consent['allow_entries'] or consent['model_release_id']!=release_id
                        or consent['model_release_hash']!=release_hash or consent['contract']!=contract):
                        blockers.append('PAPER_OPERATOR_RELEASE_SCOPE_MISMATCH')
                except Exception:blockers.append('PAPER_OPERATOR_RELEASE_REQUIRED')
            return envelope(dict(
                status='OPERATIONAL_PIPELINE_BLOCKED' if blockers else 'PAPER_MONITORING_READY',
                blockers=blockers,
                control=control_state,
                research_pipeline=app.state.auto_status,
                order_pipeline=app.state.order_pipeline_status,
                candidate_command_id=(app.state.order_pipeline_candidate_id if control_state['workflow_active'] and data_fresh else None),
                candidate_checks=app.state.order_pipeline_ticks,
                accepted_production_observations_present=data_present,
                accepted_mnq_bars_fresh=data_fresh,
                broker_evidence_provider=broker['status'],
                broker_runtime=broker,
                protective_exit_executor=broker.get('protective_dispatch','NOT_CONNECTED'),
                entry_execution_owner=os.environ.get('WORK15_ENTRY_EXECUTION_OWNER','PROGRAMGARDEN'),
                vm_entry_dispatch_enabled=os.environ.get('WORK15_VM_ENTRY_DISPATCH_ENABLED')=='1',
                automatic_broker_execution=False,
                real_orders=(broker.get('broker_confirmed_managed_order_count') if runtime else 0)))
    def weekly_competition_trade_status():
        """Count distinct broker-confirmed filled entry orders in the KST week.

        Monitoring only. Do not synthesize fills or waive order admission to
        satisfy a tournament activity requirement. The competition's exact
        transaction-count convention must be checked against its rulebook.
        """
        from datetime import timedelta
        from zoneinfo import ZoneInfo
        kst=now().tz_convert(ZoneInfo('Asia/Seoul'))
        monday=(kst-timedelta(days=kst.weekday())).normalize()
        sunday=monday+timedelta(days=7)
        result=dict(required_weekly_trades=2,
            week_start_kst=monday.isoformat(),week_end_exclusive_kst=sunday.isoformat(),
            count_basis='DISTINCT_BROKER_CONFIRMED_ENTRY_ORDER',
            completed_trades=None,remaining_trades=None,
            weekly_requirement_status='BROKER_FILL_EVIDENCE_UNAVAILABLE')
        runtime=app.state.broker_runtime
        if not runtime or not runtime.journal:
            return result
        try:
            rows=runtime.journal.db.execute(
                "SELECT DISTINCT f.order_no,f.order_date FROM work15_fill_prices f "
                "JOIN command c ON c.broker_id=f.order_no "
                "AND c.tr='CIDBT00100' WHERE f.contract=?",(contract,)).fetchall()
            count=0
            for order_no,date in rows:
                # LS brokerage order date is an exchange date; avoid guessing
                # its timezone at a week boundary.
                try:
                    day=pd.Timestamp(str(date))
                    if day.tzinfo is not None:
                        day=day.tz_convert('Asia/Seoul').normalize()
                    else:
                        day=day.tz_localize('Asia/Seoul').normalize()
                    if monday<=day<sunday:
                        count+=1
                except (ValueError,TypeError):
                    return result
            return dict(result,completed_trades=count,
                remaining_trades=max(0,2-count),
                weekly_requirement_status='MET' if count>=2 else 'BELOW_MINIMUM')
        except Exception:
            return result

    def weekly_competition_strategy_policy():
        """Apply the mandatory weekly activity target to eligible setup selection.

        Counts are broker-confirmed only; never manufacture fills or force an
        order when AI, market setup, or paper admission blocks entry.
        """
        stats=weekly_competition_trade_status()
        remaining=stats['remaining_trades']
        days_left=(pd.Timestamp(stats['week_end_exclusive_kst'])
                   -now().tz_convert('Asia/Seoul')).total_seconds()/86400
        urgent=(remaining is not None and remaining>0 and days_left<=4)
        return dict(stats,days_remaining=round(max(0,days_left),3),
            activity_shortfall_active=urgent,
            strategy_priority_mode='WEEKLY_ACTIVITY_VALID_SETUPS' if urgent
                else 'STANDARD_VALID_SETUPS',
            mandatory_rule='TWO_BROKER_CONFIRMED_ENTRIES_PER_KST_WEEK',
            trade_force_enabled=False)

    @app.get('/v1/programgarden/diagnostics')
    def programgarden_diagnostics():
        from .market_evidence_status import report
        with lock:
            # The receiver stages to the shared evidence location, which is
            # independent of the inference ledger's parent directory.
            market=report(contract=contract)
            state=control.status()
            bars=[r for r in ledger.rows('obs:') if r.get('kind')=='bar' and r.get('contract')==contract]
            latest=ledger.last('infer:')
            return envelope(dict(status='RESEARCH_RUNTIME_DIAGNOSTICS',
                control_active=state['workflow_active'],
                matched_market=market,
                model_release_id=release_id,
                model_release_status=app.state.model_release_status,
                circuit_state=ledger.circuit(),
                model_release_hash=release_hash,
                inference_blockers=app.state.last_shadow_blockers,
                operational_bar_count=len(bars),
                inference_present=latest is not None,
                broker_orders_enabled=False,real_orders=0,
                **majority_research_advisory(),
                weekly_competition=weekly_competition_strategy_policy()))

    @app.get('/v1/broker/status')
    async def broker_status():
        runtime=app.state.broker_runtime
        return envelope(dict(status='BROKER_RUNTIME_STATUS',
            broker=runtime.status() if runtime else {'status':'NOT_CONNECTED'},
            entry_execution_owner='PROGRAMGARDEN',real_orders=0))

    @app.get('/v1/broker/orderable')
    async def broker_orderable(contract:str,side:str):
        runtime=app.state.broker_runtime
        if contract!=app.state.configured_contract or side not in ('BUY','SELL') or runtime is None or runtime.paper is None:
            return envelope(dict(status='BLOCKED',verified=False,quantity=None,blockers=['BROKER_CAPACITY_NOT_AVAILABLE']))
        try:
            runtime.paper.snapshot()
            result=await runtime.paper.prices_capacity(side,'1',return_capacity=True)
            runtime.paper.snapshot()
            return envelope(dict(status='BROKER_CAPACITY_OBSERVED',**result))
        except Exception as exc:
            reason=str(exc) if type(exc) is ValueError and str(exc).replace('_','').isalnum() else 'BROKER_CAPACITY_NOT_VERIFIED'
            return envelope(dict(status='BLOCKED',verified=False,quantity=None,blockers=[reason]))

    @app.post('/v1/operations/recover-known-internal-error')
    async def recover_known_error(body:dict):
        runtime=app.state.broker_runtime
        if body!={'expected_reason':'INTERNAL_SERVICE_ERROR'}:
            return envelope(dict(status='BLOCKED',blockers=['EXPLICIT_KNOWN_FAULT_REQUIRED']))
        with lock:
            bars=[r for r in ledger.rows('obs:') if r.get('kind')=='bar' and r.get('contract')==contract]
            fresh=bool(bars) and 0<=(now()-utc(bars[-1]['start_at'])).total_seconds()-60<=120
            broker=runtime.status() if runtime else {}
            if (not fresh or broker.get('status')!='BROKER_EVIDENCE_VERIFIED'
                or broker.get('protection',{}).get('status')!='FLAT_CONFIRMED'
                or broker.get('unknown_commands',1)!=0):
                return envelope(dict(status='BLOCKED',blockers=['VERIFIED_BROKER_FLAT_AND_FRESH_MNQ_REQUIRED']))
            try:
                ledger.verify()
                ledger.recover_known_internal_error(dict(at=now().isoformat(),
                    cause='DUPLICATE_POLICY_KWARGS_FIXED',broker_observed_at=broker['observed_at'],
                    model_release_id=release_id,orders_sent=0))
                return envelope(dict(status='KNOWN_INTERNAL_ERROR_RECOVERED',real_orders=0))
            except ValueError:
                return envelope(dict(status='BLOCKED',blockers=['KNOWN_FAULT_COMPARE_AND_SWAP_REJECTED']))

    @app.post('/v1/operations/recover-known-auto-shadow-warmup')
    async def recover_known_auto_shadow_warmup(body:dict):
        # This narrowly recovers the diagnosed empty pd.concat warmup bug.
        # No synthetic bars, order dispatch, session restart or blanket SQL reset.
        if body!={'expected_reason':'AUTO_SHADOW_FAILED'}:
            return envelope(dict(status='BLOCKED',blockers=['EXPLICIT_AUTO_SHADOW_FAULT_REQUIRED']))
        with lock:
            if os.environ.get('WORK15_ENTRY_DEPLOY_LOCK')!='1':
                return envelope(dict(status='BLOCKED',blockers=['DEPLOY_LOCK_REQUIRED_FOR_RECOVERY']))
            if control.status()['workflow_active']:
                return envelope(dict(status='BLOCKED',blockers=['PG_MUST_BE_STOPPED']))
            runtime=app.state.broker_runtime
            broker=runtime.status() if runtime else {}
            if (broker.get('status')!='BROKER_EVIDENCE_VERIFIED'
                or broker.get('protection',{}).get('status')!='FLAT_CONFIRMED'
                or broker.get('unknown_commands',1)!=0):
                return envelope(dict(status='BLOCKED',blockers=['VERIFIED_BROKER_FLAT_REQUIRED']))
            observations=ledger.rows('obs:')
            # Reproduce only a defined safe snapshot outcome, with genuine,
            # recent, fully validated observations and unchanged model release.
            if not refresh_model_release():
                return envelope(dict(status='BLOCKED',blockers=['ACTIVE_MODEL_RELEASE_REQUIRED']))
            from .features import shadow_frame
            try:
                frame,blockers=shadow_frame(observations,now(),models.cases[case_id],contract)
            except Exception as exc:
                # No raw exception text, observations, credentials or stack locals.
                import traceback
                origin=traceback.extract_tb(exc.__traceback__)[-1]
                allowed={'features.py','data.py','concat.py','reshape.py','merge.py','frame.py','generic.py'}
                filename=Path(origin.filename).name
                return envelope(dict(status='BLOCKED',
                    blockers=['SNAPSHOT_FAILURE_STILL_PRESENT'],
                    failure_class=type(exc).__name__,
                    failure_file=filename if filename in allowed else 'OTHER',
                    failure_line=origin.lineno if filename in allowed else None))
            expected=['COMPLETED_5M_15M_WARMUP_MISSING']
            if frame is not None or blockers!=expected:
                return envelope(dict(status='BLOCKED',blockers=['SPECIFIC_SPARSE_WARMUP_NOT_REPRODUCED']))
            try:
                ledger.verify()
                ledger.recover_known_auto_shadow_warmup(dict(
                    at=now().isoformat(),cause='SPARSE_MINUTES_EMPTY_TECHNICAL_CONCAT',
                    model_release_id=release_id,broker_observed_at=broker.get('observed_at'),
                    orders_sent=0))
            except ValueError:
                return envelope(dict(status='BLOCKED',blockers=['AUTO_SHADOW_RECOVERY_COMPARE_AND_SWAP_REJECTED']))
            return envelope(dict(status='KNOWN_AUTO_SHADOW_WARMUP_RECOVERED',
                next_state='WAIT_FOR_REAL_MNQ_WARMUP',real_orders=0))

    def verified_completed_5m_bars():
        """Convert only the existing attested one-minute LS DEMO receipts.

        No history interpolation or speculative incomplete candles.
        """
        from datetime import timezone,timedelta
        from ...core import Bar
        bars=[r for r in ledger.rows('obs:') if
              r.get('kind')=='bar' and r.get('contract')==contract and
              r.get('completed') is True and r.get('source')=='LS_DEMO' and
              r.get('actual_contract') is True and
              r.get('provider_clock_verified') is True and
              r.get('roll_verified') is True]
        minutes={}
        for r in bars:
            start=utc(r['start_at']).to_pydatetime().astimezone(timezone.utc)
            if start.second or start.microsecond:continue
            minutes[start]=r
        completed=[]
        for start in sorted(minutes):
            if start.minute%5:continue
            segment=[minutes.get(start+timedelta(minutes=k)) for k in range(5)]
            if any(v is None for v in segment):continue
            end=start+timedelta(minutes=5)
            if end>datetime.now(timezone.utc):continue
            completed.append(Bar(close_time=end,open=float(segment[0]['open']),
                high=max(float(v['high']) for v in segment),
                low=min(float(v['low']) for v in segment),
                close=float(segment[-1]['close']),
                volume=sum(float(v['volume']) for v in segment)))
        if len(completed)<35:
            raise TradingLoopBlocked('COMPLETED_FIVE_MINUTE_HISTORY_MISSING')
        latest=completed[-1].close_time
        if not 0<=(datetime.now(timezone.utc)-latest).total_seconds()<=600:
            raise TradingLoopBlocked('COMPLETED_FIVE_MINUTE_HISTORY_STALE')
        if any(b.close_time-a.close_time!=timedelta(minutes=5)
               for a,b in zip(completed[-35:-1],completed[-34:])):
            raise TradingLoopBlocked('COMPLETED_FIVE_MINUTE_HISTORY_GAPPED')
        return completed[-200:]

    def prepare_operational_candidate(candidate, runtime, *, broker_orderable_quantity):
        """One source of quantity and sized id for preview and atomic claim.

        Broker and margin evidence are supplied by the existing private
        runtime; never inferred from an AI signal or HTTP caller.
        """
        if runtime is None or runtime.paper is None:
            raise TradingLoopBlocked('BROKER_RUNTIME_UNAVAILABLE')
        facts_provider=getattr(runtime,'sizing_facts_with_margin_evidence',None)
        margin_provider=getattr(runtime,'margin_evidence_provider',None)
        limits_provider=getattr(runtime,'approved_risk_limits_provider',None)
        if not all(callable(x) for x in (facts_provider,margin_provider,limits_provider)):
            raise TradingLoopBlocked('BROKER_MARGIN_AND_RISK_PROVIDER_REQUIRED')
        # Direction is exclusively the four-family majority. Risk sizing remains.
        margin_evidence=margin_provider()
        risk_limits=limits_provider(candidate)
        facts=facts_provider(margin_evidence=margin_evidence)
        from .dynamic_sizing import StrategyRiskLimits
        from .canonical_trading_policy import sized_candidate_facts
        from dataclasses import replace
        from decimal import Decimal
        import hashlib
        if not isinstance(risk_limits,StrategyRiskLimits):
            raise TradingLoopBlocked('APPROVED_RISK_POLICY_REQUIRED')
        if Decimal(str(candidate.stop_points))!=Decimal(str(risk_limits.stop_distance_points)):
            raise TradingLoopBlocked('CANDIDATE_STOP_RISK_POLICY_MISMATCH')
        size=sized_candidate_facts(facts,risk_limits)
        # CIDBQ01400 QryTpCode=1 is the executable broker's
        # contract/side/price-specific entry ceiling. It is NOT initial
        # margin per contract and cannot replace risk-budget approval.
        if (type(broker_orderable_quantity) is not int or
                broker_orderable_quantity<0):
            raise TradingLoopBlocked('BROKER_ORDERABLE_QUANTITY_UNVERIFIED')
        quantity=min(size['quantity'],broker_orderable_quantity)
        if quantity<1:raise TradingLoopBlocked('NO_APPROVED_CONTRACT_QUANTITY')
        command_id=hashlib.sha256(json.dumps(
            ['WORK15_SIZED_ORDER_V2',candidate.command_id,quantity,candidate.limit_price],
            separators=(',',':')).encode()).hexdigest()
        return replace(candidate,quantity=quantity,command_id=command_id)

    async def build_strategy_order_plan(runtime, *, candidate=None):
        """Strategy owns the final sized plan. Approval must not resize it."""
        if candidate is None:
            candidate=candidate_from_four_family()
        if candidate is None:
            raise TradingLoopBlocked('FOUR_FAMILY_HOLD')
        if runtime is None or runtime.paper is None:
            raise TradingLoopBlocked('BROKER_RUNTIME_UNAVAILABLE')
        capacity=await runtime.paper.prices_capacity(candidate.side,'1',
            return_capacity=True)
        if (capacity.get('verified') is not True
                or capacity.get('contract')!=contract
                or capacity.get('side')!=candidate.side):
            raise TradingLoopBlocked('BROKER_ENTRY_CAPACITY_UNVERIFIED')
        price=capacity.get('price')
        if (type(price) not in (int,float) or not np.isfinite(price)
                or price<=0 or abs(price*4-round(price*4))>1e-8):
            raise TradingLoopBlocked('BROKER_LIMIT_PRICE_INVALID')
        from dataclasses import replace
        # The strategy freezes the broker-attested executable limit price
        # before sizing/claim. Admission may reject but never silently reprice.
        candidate=replace(candidate,limit_price=float(price))
        return prepare_operational_candidate(candidate,runtime,
            broker_orderable_quantity=capacity.get('quantity'))

    def approve_unchanged_strategy_plan(plan, requested_command_id):
        """Admission checks identity, not direction, size or risk recalculation."""
        if (plan.command_id!=requested_command_id
                or plan.quantity<1 or plan.side not in ('BUY','SELL')):
            raise TradingLoopBlocked('STRATEGY_PLAN_CHANGED_OR_INVALID')
        return plan

    @app.post('/v1/programgarden/entry/claim')
    async def pg_entry_claim(body:dict):
        if os.environ.get('WORK15_ENTRY_EXECUTION_OWNER')=='WORK15_VM':
            return envelope(dict(status='BLOCKED',blockers=['PROGRAMGARDEN_ENTRY_OWNER_DISABLED'],
                                 order_authorized=False,transport_attempted=False))
        # A research candidate is never an order release. The actual broker
        # transport remains locked pending the separate user-approved release.
        if set(body)!={'command_id','generation'} or type(body.get('generation')) is not int or body['generation']<1:
            return JSONResponse(envelope(dict(status='BLOCKED',blockers=['CLAIM_FIELDS_INVALID'])),status_code=422)
        runtime=app.state.broker_runtime
        reasons=[]
        state=control.status()
        if not state['workflow_active'] or body.get('generation')!=state['generation']:
            reasons.append('PG_LEASE_INACTIVE_OR_STALE')
        if ledger.circuit():reasons.append('RESEARCH_CIRCUIT_OPEN')
        if not runtime or runtime.status()['status']!='BROKER_EVIDENCE_VERIFIED':
            reasons.append('BROKER_EVIDENCE_NOT_VERIFIED')
        if reasons:return envelope(dict(status='BLOCKED',blockers=reasons,order_authorized=False,real_orders=0))
        signal=await signal_payload(check_paper=False)
        if signal.get('status')!='RESEARCH_SIGNAL':
            return envelope(dict(status='BLOCKED',blockers=[signal.get('paper_blocker','NO_ORDER_AUTHORIZED_SIGNAL')],order_authorized=False,real_orders=0))
        try:
            with lock:
                candidate=candidate_from_four_family()
            if candidate is None:raise ValueError('CANDIDATE_CHANGED')
            source_command_id=candidate.command_id
            plan=await build_strategy_order_plan(runtime,candidate=candidate)
            approve_unchanged_strategy_plan(plan,body['command_id'])
            def still_current():
                c=control.status()
                return (c['workflow_active'] and c['generation']==body['generation'] and not ledger.circuit()
                    and candidate_from_four_family().command_id==source_command_id)
            claim=await runtime.paper.claim(plan,still_current=still_current)
            out=envelope(claim)
            # Permission comes from the single durable, signed paper claim.
            # Research/status/control endpoints retain their false policy.
            out.update(execution_permitted=claim['execution_permitted'],order_authorized=claim['order_authorized'])
            return out
        except (ValueError,ResearchSignalBlocked,JournalBlocked,LiveAdmissionBlocked,TradingLoopBlocked,CanonicalPolicyBlocked,SizingBlocked) as exc:
            reason=str(exc) if str(exc).replace('_','').isalnum() else 'ENTRY_CLAIM_REJECTED'
            return envelope(dict(status='BLOCKED',blockers=[reason],order_authorized=False,real_orders=0))

    @app.get('/v1/programgarden/execution-status')
    async def vm_execution_status(command_id:str=''):
        import re
        runtime=app.state.broker_runtime
        state=None
        if command_id and not re.fullmatch('[0-9a-f]{64}',command_id):
            return JSONResponse(envelope(dict(status='BLOCKED',blockers=['COMMAND_ID_INVALID'])),status_code=422)
        if runtime and runtime.journal and command_id:
            state=runtime.journal.command_status(command_id)
            protection=runtime.fill_manager.status() if runtime.fill_manager else {}
            snap=runtime.snapshot or {}
            if (state is not None and snap.get('rest_verified') is True
                and time.monotonic()-runtime.last_poll<=15
                and protection.get('status')=='CONFIRMED_FILL_PROTECTION_LEVELS_READY'
                and protection.get('levels',{}).get('command_id')==command_id):
                state.update(fill_confirmed=True,
                    confirmed_entry_price=protection['confirmed_entry_price'],
                    confirmed_open_quantity=protection['position_quantity'],
                    protection=protection)
        return envelope(dict(status='VM_EXECUTION_STATUS',execution_owner=os.environ.get(
            'WORK15_ENTRY_EXECUTION_OWNER','PROGRAMGARDEN'),command=state,
            deployed_commit=os.environ.get('WORK15_DEPLOYED_COMMIT'),
            broker_runtime=runtime.status() if runtime else {'status':'NOT_CONNECTED'},
            entry_deploy_locked=os.environ.get('WORK15_ENTRY_DEPLOY_LOCK')=='1',
            vm_entry_dispatch_enabled=os.environ.get('WORK15_VM_ENTRY_DISPATCH_ENABLED')=='1',
            order_authorized=False))

    @app.post('/v1/programgarden/entry/execute')
    async def vm_entry_execute(body:dict):
        # Orchestration is not authority. Re-derive and compare the exact
        # current server plan; never accept a client-supplied price or size.
        import re
        required={'command_id','generation','dry_run'}
        if (set(body)!=required or not re.fullmatch('[0-9a-f]{64}',str(body.get('command_id','')))
            or type(body.get('generation')) is not int or body['generation']<1
            or type(body.get('dry_run')) is not bool):
            return JSONResponse(envelope(dict(status='BLOCKED',blockers=['VM_EXECUTION_FIELDS_INVALID'],
                                              transport_attempted=False)),status_code=422)
        if body['dry_run']:
            return envelope(dict(status='HOLD',reason='VM_EXECUTION_DRY_RUN_NO_TRANSMISSION',
                command_id=body['command_id'],transport_attempted=False,order_authorized=False,
                execution_owner=os.environ.get('WORK15_ENTRY_EXECUTION_OWNER','PROGRAMGARDEN')))
        if mode!='SHADOW':
            return envelope(dict(status='BLOCKED',blockers=['REPLAY_NEVER_DISPATCH'],
                                 transport_attempted=False,order_authorized=False))
        if os.environ.get('WORK15_ENTRY_EXECUTION_OWNER')!='WORK15_VM':
            return envelope(dict(status='BLOCKED',blockers=['VM_ENTRY_OWNER_NOT_CONFIGURED'],
                                 transport_attempted=False,order_authorized=False))
        runtime=app.state.broker_runtime
        if runtime and runtime.journal:
            recorded=runtime.journal.command_status(body['command_id'])
            if recorded is not None:
                return envelope(dict(recorded,status='VM_ENTRY_ALREADY_RECORDED',
                                     transport_attempted=False,execution_owner='WORK15_VM'))
        reasons=[]
        c=control.status()
        if os.environ.get('WORK15_ENTRY_DEPLOY_LOCK')=='1':reasons.append('ENTRY_DEPLOY_LOCK_ACTIVE')
        if os.environ.get('WORK15_VM_ENTRY_DISPATCH_ENABLED')!='1':
            reasons.append('SEPARATE_VM_DEMO_DISPATCH_APPROVAL_REQUIRED')
        if not c['workflow_active'] or c['generation']!=body['generation']:
            reasons.append('PG_LEASE_INACTIVE_OR_STALE')
        if ledger.circuit():reasons.append('RESEARCH_CIRCUIT_OPEN')
        if not runtime or not runtime.paper or runtime.status()['status']!='BROKER_EVIDENCE_VERIFIED':
            reasons.append('BROKER_EVIDENCE_NOT_VERIFIED')
        if reasons:return envelope(dict(status='BLOCKED',blockers=reasons,transport_attempted=False,
                                       order_authorized=False,execution_owner='WORK15_VM'))
        try:
            with lock:candidate=candidate_from_four_family()
            if candidate is None:raise ValueError('NO_ORDER_AUTHORIZED_SIGNAL')
            source_id=candidate.command_id
            plan=await build_strategy_order_plan(runtime,candidate=candidate)
            approve_unchanged_strategy_plan(plan,body['command_id'])
            def current():
                state=control.status()
                value=candidate_from_four_family()
                return (state['workflow_active'] and state['generation']==body['generation']
                    and not ledger.circuit() and value is not None and value.command_id==source_id)
            return envelope(await runtime.paper.execute_entry(plan,still_current=current))
        except (ValueError,ResearchSignalBlocked,JournalBlocked,LiveAdmissionBlocked,
                TradingLoopBlocked,CanonicalPolicyBlocked,SizingBlocked,PermissionError) as exc:
            reason=str(exc)
            return envelope(dict(status='BLOCKED',blockers=[reason if reason.isupper()
                and reason.replace('_','').isalnum() else 'VM_ENTRY_REJECTED'],
                transport_attempted=False,order_authorized=False,execution_owner='WORK15_VM'))

    @app.post('/v1/programgarden/order-result')
    async def pg_order_result(body:dict):
        if os.environ.get('WORK15_ENTRY_EXECUTION_OWNER')=='WORK15_VM':
            return envelope(dict(status='BLOCKED',blockers=['VM_OWNS_ORDER_RESULTS'],order_authorized=False))
        runtime=app.state.broker_runtime
        if set(body)!={'command_id','result'} or runtime is None:
            return JSONResponse(envelope(dict(status='BLOCKED',blockers=['BROKER_ORDER_RESULT_UNAVAILABLE'])),status_code=409)
        try:return envelope(runtime.record_pg_ack(body['command_id'],body['result']))
        except Exception:
            return JSONResponse(envelope(dict(status='BLOCKED',blockers=['ORDER_RECONCILIATION_REQUIRED'])),status_code=409)

    @app.post('/v1/programgarden/broker-event')
    async def pg_broker_event(body:dict):
        runtime=app.state.broker_runtime
        if (runtime is None or runtime.journal is None or set(body)!={'channel','event'}
            or body['channel'] not in ('accepted','filled','modified','cancelled','rejected')):
            return envelope(dict(status='BLOCKED',blockers=['PG_BROKER_EVENT_OWNER_UNAVAILABLE']))
        events=body['event'] if isinstance(body['event'],list) else [body['event']]
        if len(events)>20 or any(not isinstance(e,dict) for e in events):
            return envelope(dict(status='BLOCKED',blockers=['PG_BROKER_EVENT_INVALID']))
        kept=('order_id','symbol','side','quantity','filled_quantity','filled_price',
              'status','tr_cd','svc_id','order_date','fill_no','fill_time')
        added=0
        for event in events:
            safe={k:event[k] for k in kept if k in event}
            fingerprint=digest(dict(channel=body['channel'],event=safe))
            added+=int(runtime.journal.event('PG:'+fingerprint,fingerprint))
        return envelope(dict(status='PG_EVENT_AUDITED_NOT_POSITION_PROOF',new_events=added,
                             broker_position_reconciliation_required=True,real_orders=0))

    @app.post('/v1/programgarden/broker-events')
    async def pg_broker_events(body:dict):
        if set(body)!={'events'} or not isinstance(body['events'],list) or not 1<=len(body['events'])<=20:
            return envelope(dict(status='BLOCKED',blockers=['PG_EVENT_BATCH_INVALID']))
        added=0
        for item in body['events']:
            if not isinstance(item,dict):return envelope(dict(status='BLOCKED',blockers=['PG_EVENT_BATCH_INVALID']))
            if item.get('channel')=='order_result':
                payload=item.get('event')
                if not isinstance(payload,dict):return envelope(dict(status='BLOCKED',blockers=['PG_EVENT_BATCH_INVALID']))
                result=await pg_order_result(payload)
                if not isinstance(result,dict) or result.get('status')!='BROKER_ACK_NOT_FILL':
                    return envelope(dict(status='BLOCKED',blockers=['PG_ACK_BATCH_NOT_RECONCILED']))
            else:
                result=await pg_broker_event(item)
                if result.get('status')!='PG_EVENT_AUDITED_NOT_POSITION_PROOF':return result
                added+=result['new_events']
        return envelope(dict(status='PG_EVENTS_AUDITED',new_events=added,
                             broker_position_reconciliation_required=True,real_orders=0))

    FOUR_FAMILY_RELEASE_ID='four-family-majority-v1'
    FOUR_FAMILY_RELEASE_HASH=hashlib.sha256(
        b'WORK15_FOUR_FAMILY_MAJORITY_CANONICAL_TECHNICAL_ATR_V1').hexdigest()

    def four_family_publication():
        path=Path(os.environ.get('WORK15_FOUR_FAMILY_RESEARCH_PATH',
            '/var/lib/work15/four_family_research_latest.json'))
        data=json.loads(path.read_text(encoding='utf-8'))
        handoff=data.get('handoff')
        decision=pd.Timestamp(data.get('decision_at_utc'))
        if (data.get('event')!='WORK15_FOUR_FAMILY_RESEARCH_PUBLICATION'
            or data.get('analysis_complete') is not True
            or data.get('execution_permitted') is not False
            or data.get('order_intent_created') is not False
            or not isinstance(handoff,dict)
            or handoff.get('contract')!=contract
            or handoff.get('price_source')!='LS_DEMO_O3103_ONLY'
            or decision.tzinfo is None
            or not 0<=(now()-decision.tz_convert('UTC')).total_seconds()<=1800):
            raise ResearchSignalBlocked('FOUR_FAMILY_PUBLICATION_INVALID_OR_STALE')
        votes=handoff.get('comparison')
        if not isinstance(votes,dict) or set(votes)!={'P','PN','PM','PMN'}:
            raise ResearchSignalBlocked('FOUR_FAMILY_VOTES_MISSING')
        directions=[]
        for family in ('P','PN','PM','PMN'):
            vote=votes[family]
            if not isinstance(vote,dict):
                raise ResearchSignalBlocked('FOUR_FAMILY_VOTE_INVALID')
            score=vote.get('research_long_minus_short_R')
            if not isinstance(score,(int,float)) or not np.isfinite(score):
                raise ResearchSignalBlocked('FOUR_FAMILY_SCORE_UNAVAILABLE')
            direction='LONG' if score>0 else 'SHORT' if score<0 else 'HOLD'
            if vote.get('research_direction')!=direction:
                raise ResearchSignalBlocked('FOUR_FAMILY_DIRECTION_MISMATCH')
            directions.append(direction)
        majority=('LONG' if directions.count('LONG')>directions.count('SHORT')
                  else 'SHORT' if directions.count('SHORT')>directions.count('LONG')
                  else 'HOLD')
        if (data.get('research_consensus_direction')!=majority
            or handoff.get('research_consensus_direction')!=majority):
            raise ResearchSignalBlocked('FOUR_FAMILY_MAJORITY_MISMATCH')
        return data,majority

    def majority_research_advisory():
        try:
            _,direction=four_family_publication()
            return dict(research_majority_direction=direction,
                research_majority_status='CURRENT_FOUR_FAMILY',
                research_majority_order_eligible=direction!='HOLD')
        except (OSError,ValueError,TypeError,KeyError,ResearchSignalBlocked):
            return dict(research_majority_direction='HOLD',
                research_majority_status='STALE_OR_UNAVAILABLE',
                research_majority_order_eligible=False)

    def majority_strategy_input():
        advisory=majority_research_advisory()
        direction=advisory['research_majority_direction']
        return dict(strategy_direction=direction,
            strategy_side={'LONG':'BUY','SHORT':'SELL','HOLD':'HOLD'}[direction],
            strategy_input_source='FOUR_FAMILY_MAJORITY',
            strategy_input_status=advisory['research_majority_status'],
            strategy_input_executable=False)

    def candidate_from_four_family():
        publication,direction=four_family_publication()
        if direction=='HOLD':
            return None
        # The strategy uses existing completed-bar technical measurements for
        # ATR risk levels; no second AI direction or technical vote is needed.
        from .canonical_trading_policy import technical_context,STOP_ATR_MULTIPLE,TARGET_ATR_MULTIPLE
        context=technical_context(verified_completed_5m_bars())
        # The four-family vote owns direction; existing strategy families own
        # entry timing. Do not generate an order when no matching setup exists.
        setups=[x for x in context['candidates'] if x['side']==direction]
        if not setups:
            raise TradingLoopBlocked('NO_MATCHING_STRATEGY_ENTRY_SETUP')
        weekly=weekly_competition_strategy_policy()
        # Once the week is more than halfway over and the rule is unmet,
        # prefer an already-valid frequent trend/pullback setup. No relaxation
        # of AI direction, technical setup, signed release or account limits.
        if weekly['activity_shortfall_active']:
            family_rank={'TREND':0,'PULLBACK':1,'MEAN_REVERSION':2,
                         'BREAKOUT':3,'EVENT':4}
        else:
            family_rank={'BREAKOUT':0,'TREND':1,'PULLBACK':2,
                         'MEAN_REVERSION':3,'EVENT':4}
        setup=min(setups,key=lambda x:family_rank.get(x['family'],99))
        atr=float(context['technical']['atr14'])
        if not np.isfinite(atr) or atr<=0:
            raise TradingLoopBlocked('STRATEGY_ATR_UNAVAILABLE')
        identity=hashlib.sha256(json.dumps(
            {'publication_decision':publication['decision_at_utc'],
             'contract':contract,'comparison':publication['handoff']['comparison'],
             'direction':direction},sort_keys=True,
            separators=(',',':')).encode()).hexdigest()
        feature_hash=hashlib.sha256(json.dumps(
            {'publication':identity,'technical_at':context['technical']['as_of'],
             'atr14':atr,'strategy_family':setup['family'],
             'strategy_pattern':setup['pattern'],
             'strategy_level':setup['level'],
             'weekly_activity_priority':weekly['strategy_priority_mode']},sort_keys=True,
            separators=(',',':')).encode()).hexdigest()
        command_id=hashlib.sha256(json.dumps(
            ['WORK15_FOUR_FAMILY_CANDIDATE_V1',identity,feature_hash,direction],
            separators=(',',':')).encode()).hexdigest()
        return OrderCandidate(command_id,identity,contract,
            'BUY' if direction=='LONG' else 'SELL',1,
            atr*STOP_ATR_MULTIPLE,atr*TARGET_ATR_MULTIPLE,15,
            feature_hash,FOUR_FAMILY_RELEASE_ID,FOUR_FAMILY_RELEASE_HASH)

    def binary_direction_advisory():
        """Separate model direction from legacy BUY/SELL/HOLD order permission."""
        unavailable=dict(model_direction=None,model_direction_status='UNAVAILABLE',
                         model_time=None,direction_signal='HOLD')
        if mode != 'SHADOW' or ledger.circuit() or app.state.model_release_status != 'ACTIVE':
            return unavailable
        inferred=ledger.last('infer:')
        if not isinstance(inferred,dict):
            return unavailable
        source=inferred.get('source')
        if (inferred.get('case_id')!=case_id
            or inferred.get('model_release_id')!=release_id
            or inferred.get('model_release_hash')!=release_hash
            or inferred.get('mode')!='SHADOW'
            or inferred.get('execution_permitted') is not False
            or not isinstance(source,dict)
            or source.get('kind')!='LS_DEMO_SHADOW_RECEIPT'
            or source.get('contract')!=contract
            or source.get('actual_mnq') is not True
            or inferred.get('model_direction') not in ('LONG','SHORT')):
            return unavailable
        try:
            age=(now()-utc(source['last_completed_bar_at'])).total_seconds()
            if not 0 <= age <= 120:
                return unavailable
            decision_at=utc(inferred['decision_at']).isoformat()
        except (KeyError,TypeError,ValueError):
            return unavailable
        return dict(model_direction=inferred['model_direction'],
                    model_direction_status='RESEARCH_DIRECTION_AVAILABLE',
                    model_time=decision_at,direction_signal=inferred['model_direction'],
                    model_input_coverage=source.get('input_coverage'))

    @app.get('/v1/programgarden/signal')
    async def programgarden_signal():
        return await signal_payload()

    async def signal_payload(check_paper=True):
        # One source of direction and candidate for preview and atomic claim.
        with lock:
            state=control.status()
            # Read-only model direction must not depend on the *legacy* Work15
            # control lease. The new ProgramGarden project owns its own run
            # state and broker order gates; this API never grants order release.
            # Opt-in only after the real price, PIT macro and news providers
            # have all been installed. Do not silently fall back to P-only.
            direction_advisory=(live_four_family_direction()
                if os.environ.get('WORK15_FOUR_FAMILY_LIVE')=='1'
                else binary_direction_advisory())
            blocked=dict(hold_signal(contract),status='HOLD',side='HOLD',
                order_authorized=False,execution_permitted=False,
                **direction_advisory,
                **majority_research_advisory(),**majority_strategy_input(),
                weekly_competition=weekly_competition_strategy_policy())
            if ledger.circuit() or not state['workflow_active']:
                return envelope(dict(blocked,reason='CONTROL_OR_RESEARCH_INACTIVE'))
            try:
                candidate=candidate_from_four_family()
                if candidate is None:
                    return envelope(dict(blocked,reason='FOUR_FAMILY_HOLD'))
                result=envelope(dict(candidate_signal(candidate),
                    **direction_advisory,
                    **majority_research_advisory(),**majority_strategy_input(),
                    weekly_competition=weekly_competition_strategy_policy(),
                    status='RESEARCH_SIGNAL',side=candidate.side,
                    inference_id=candidate.inference_id,feature_hash=candidate.feature_hash,
                    stop_points=candidate.stop_points,target_points=candidate.target_points,
                    horizon_minutes=candidate.horizon_minutes,
                    pg_generation=state['generation'],order_authorized=False,
                    execution_permitted=False))
            except (OSError,ValueError,TypeError,KeyError,
                    ResearchSignalBlocked,TradingLoopBlocked,CanonicalPolicyBlocked,SizingBlocked) as exc:
                reason=str(exc)
                return envelope(dict(blocked,reason=reason
                    if reason.isupper() and reason.replace('_','').isalnum()
                    else 'FOUR_FAMILY_STRATEGY_UNAVAILABLE'))
        runtime=app.state.broker_runtime
        if check_paper and runtime and runtime.paper:
            try:
                plan=await build_strategy_order_plan(runtime,candidate=candidate)
                result.update(candidate_signal(plan),side=plan.side,limit_price=plan.limit_price)
                # Preview does not reserve or transmit an order. The subsequent
                # atomic claim repeats broker, release and duplicate checks.
                await runtime.paper.prepare(plan,owner=os.environ.get('WORK15_ENTRY_EXECUTION_OWNER','PROGRAMGARDEN'))
                state=control.status()
                if not state['workflow_active'] or state['generation']!=result['pg_generation'] or ledger.circuit():
                    return envelope(dict(blocked,reason='CONTROL_CHANGED_DURING_PREFLIGHT'))
                result.update(status='PAPER_ENTRY_READY',order_authorized=True,execution_permitted=True)
            except Exception as exc:
                code=str(exc)
                result['paper_blocker']=code if code.isupper() and code.replace('_','').isalnum() else 'PAPER_PREFLIGHT_BLOCKED'
        return result

    @app.get('/v1/ledger/status',response_model=SafeResponse)
    def status():return envelope(dict(status='AUDITED',journal=ledger.verify(),replay_rows=len([r for r in ledger.rows('forward:') if r['mode']=='REPLAY']),shadow_rows=len([r for r in ledger.rows('forward:') if r['mode']=='SHADOW']),fake_broker_state=fake.state(),circuit=ledger.circuit()))
    raw_openapi=app.openapi
    def secured_openapi():
        result=raw_openapi();result.setdefault('components',{}).setdefault('securitySchemes',{})['Work15Bearer']={'type':'http','scheme':'bearer'};result['security']=[{'Work15Bearer':[]}];return result
    app.openapi=secured_openapi
    async def auto_shadow_loop():
        # The server owns the observation/inference/journal cycle; PG may stop.
        # It still requires a separate authenticated real market-data receiver.
        while True:
            await asyncio.sleep(1)
            if mode!='SHADOW':continue
            app.state.auto_ticks+=1
            stage='SNAPSHOT'
            try:
                with lock:
                    s=snapshot_payload()
                    app.state.last_shadow_blockers=list(s.get('blockers',[]))
                    if not s.get('ready'):
                        app.state.auto_status='BLOCKED_DATA_OR_CIRCUIT'
                        app.state.order_pipeline_status='BLOCKED_DATA_OR_CIRCUIT'
                        app.state.order_pipeline_candidate_id=None
                        continue
                    stage='INFER'
                    r=infer(InferRequest(event_id=s['event_id'],execution_permitted=False))
                    if r.get('status')=='INFERRED':
                        # Read the actual frozen SHADOW inference and the shared PG
                        # control lease. This is a live runtime integration of the
                        # research->candidate boundary, never an order release.
                        app.state.order_pipeline_ticks+=1
                        cstate=control.status()
                        if not cstate['workflow_active']:
                            app.state.order_pipeline_status='BLOCKED_PG_STOPPED_OR_EXPIRED'
                            app.state.order_pipeline_candidate_id=None
                        else:
                            try:
                                candidate=candidate_from_inference(r,expected_contract=contract)
                                app.state.order_pipeline_candidate_id=(candidate.command_id if candidate else None)
                                app.state.order_pipeline_status=('RESEARCH_CANDIDATE_AWAITING_BROKER_EVIDENCE' if candidate else 'RESEARCH_HOLD')
                            except ResearchSignalBlocked as exc:
                                app.state.order_pipeline_candidate_id=None
                                app.state.order_pipeline_status='BLOCKED_'+str(exc)
                        stage='JOURNAL'
                        j=journal(JournalRequest(inference_id=r['inference_id'],execution_permitted=False));app.state.auto_status=j['status']
                    else:
                        app.state.auto_status='BLOCKED_INFERENCE'
                        app.state.order_pipeline_status='BLOCKED_INFERENCE'
                        app.state.order_pipeline_candidate_id=None
            except Exception as exc:
                # Preserve the fail-closed circuit, but expose bounded,
                # non-secret diagnostics for failures that happen before inference.
                # Never log payloads, broker responses, credentials or stack locals.
                import logging
                logging.getLogger('work15.auto_shadow').error(
                    'AUTO_SHADOW_FAILED stage=%s exception_class=%s',
                    stage, type(exc).__name__)
                app.state.auto_failure_stage=stage
                app.state.auto_failure_class=type(exc).__name__
                ledger.trip('AUTO_SHADOW_FAILED')
                app.state.auto_status='BLOCKED_INTERNAL_ERROR'
                app.state.order_pipeline_status='BLOCKED_INTERNAL_ERROR'
                app.state.order_pipeline_candidate_id=None
    async def direction_refresh_loop():
        # Independent model-only refresh: does not create order candidates.
        while True:
            await asyncio.sleep(30)
            try:
                with lock:
                    direction=live_four_family_direction()
                    app.state.direction_status=direction.get('status','DIRECTION_UNAVAILABLE')
            except Exception:
                # Do not trip the trading circuit for research-only failures.
                app.state.direction_status='DIRECTION_REFRESH_FAILED'

    @asynccontextmanager
    async def lifespan(application):
        direction_task=asyncio.create_task(direction_refresh_loop())
        task=asyncio.create_task(auto_shadow_loop())
        broker_task=None
        if mode=='SHADOW' and os.environ.get('WORK15_BROKER_READ_RUNTIME')=='1':
            from .sdk_broker_runtime import SDKBrokerRuntime
            app.state.broker_runtime=SDKBrokerRuntime(Path(__file__).resolve().parents[4],contract,
                entry_active=lambda:control.status()['workflow_active'])
            broker_task=asyncio.create_task(app.state.broker_runtime.run())
        try:yield
        finally:
            direction_task.cancel()
            with suppress(asyncio.CancelledError):await direction_task
            task.cancel()
            with suppress(asyncio.CancelledError):await task
            if broker_task:
                broker_task.cancel()
                with suppress(asyncio.CancelledError):await broker_task
            control.close()
            ledger.close()
    app.router.lifespan_context=lifespan
    return app

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--assets',required=True);a.add_argument('--db',required=True);a.add_argument('--mode',choices=['REPLAY','SHADOW'],default='SHADOW');a.add_argument('--case');a.add_argument('--contract',default='MNQZ26');a.add_argument('--port',type=int,default=8765);v=a.parse_args()
    # Loopback only. Public TLS ingress is an operator-owned deployment concern.
    import uvicorn
    app=create_app(v.assets,v.db,os.environ.get('WORK15_SERVICE_TOKEN',''),v.mode,v.case,v.contract)
    uvicorn.run(app,host='127.0.0.1',port=v.port,access_log=False)


