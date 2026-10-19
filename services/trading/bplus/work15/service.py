"""Authenticated external Python inference service. No order/account endpoints."""
from pathlib import Path
import argparse,os,json,secrets,threading,time,asyncio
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
from .research_order_bridge import candidate_from_inference,ResearchSignalBlocked
from .signal_contract import hold_signal,candidate_signal
from .model_releases import ModelReleaseRegistry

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
        value=req.headers.get('authorization','')
        if not secrets.compare_digest(value,'Bearer '+token):return JSONResponse(envelope(dict(status='BLOCKED',blockers=['AUTHENTICATION_REQUIRED'])),status_code=401)
        length=req.headers.get('content-length')
        if length and int(length)>2_000_000:return JSONResponse(envelope(dict(status='BLOCKED',blockers=['REQUEST_TOO_LARGE'])),status_code=413)
        try:return await call_next(req)
        except Exception:
            ledger.trip('INTERNAL_SERVICE_ERROR');return JSONResponse(envelope(dict(status='BLOCKED',blockers=['INTERNAL_SERVICE_ERROR'])),status_code=503)
    @app.get('/health',response_model=SafeResponse)
    def health():return envelope(dict(status='READY' if not ledger.circuit() else 'BLOCKED',ready=not bool(ledger.circuit()),mode=mode,case_id=case_id,uptime_seconds=time.monotonic()-boot,circuit=ledger.circuit(),journal=ledger.verify(),model_manifest_hash=digest(models.manifest),auto_shadow_enabled=mode=='SHADOW',auto_shadow_ticks=app.state.auto_ticks,auto_shadow_status=app.state.auto_status,real_orders=0))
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
            at=x.index[0].isoformat();source=dict(kind='LS_DEMO_SHADOW_RECEIPT',actual_mnq=True,contract=x.attrs['contract'],last_completed_bar_at=x.attrs['last_completed_bar_at'],independent=False)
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
                result=dict(case_id=case_id,decision_at=snap['at'],mode=mode,prediction=p[0].tolist(),research_signal=models.signal(case_id,x,p),source=snap['source'],feature_hash=digest(snap['values']),model_version='Work13/14_FROZEN_WFO',model_release_id=release_id,model_release_hash=release_hash,model_hashes=relevant,approved_strategies=0,execution_permitted=False,operational_side='HOLD',operational_quantity=0)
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
            blockers.extend(('BROKER_EVIDENCE_PROVIDER_NOT_CONNECTED',
                             'PROTECTIVE_EXIT_EXECUTOR_NOT_CONNECTED'))
            return envelope(dict(
                status='OPERATIONAL_PIPELINE_BLOCKED',
                blockers=blockers,
                control=control_state,
                research_pipeline=app.state.auto_status,
                order_pipeline=app.state.order_pipeline_status,
                candidate_command_id=(app.state.order_pipeline_candidate_id if control_state['workflow_active'] and data_fresh else None),
                candidate_checks=app.state.order_pipeline_ticks,
                accepted_production_observations_present=data_present,
                accepted_mnq_bars_fresh=data_fresh,
                broker_evidence_provider='NOT_CONNECTED',
                protective_exit_executor='NOT_CONNECTED',
                automatic_broker_execution=False,real_orders=0))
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
                operational_bar_count=len(bars),
                inference_present=latest is not None,
                broker_orders_enabled=False,real_orders=0))

    @app.get('/v1/programgarden/signal')
    def programgarden_signal():
        # A read-only research candidate. Broker order admission is separate.
        with lock:
            state=control.status()
            blocked=dict(hold_signal(contract),status='HOLD',side='HOLD',
                         order_authorized=False,execution_permitted=False)
            if not refresh_model_release():
                return envelope(dict(blocked,reason='MODEL_RELEASE_REJECTED'))
            if mode!='SHADOW' or ledger.circuit() or not state['workflow_active']:
                return envelope(dict(blocked,reason='CONTROL_OR_RESEARCH_INACTIVE'))
            latest=ledger.last('infer:')
            if not latest:
                return envelope(dict(blocked,reason='NO_LIVE_INFERENCE'))
            if latest.get('model_release_id')!=release_id or latest.get('model_release_hash')!=release_hash:
                return envelope(dict(blocked,reason='INFERENCE_FROM_PREVIOUS_MODEL_RELEASE'))
            try:
                source=latest['source']
                if (latest.get('mode')!='SHADOW' or
                    source.get('contract')!=contract or
                    (now()-utc(source['last_completed_bar_at'])).total_seconds()>120):
                    return envelope(dict(blocked,reason='STALE_OR_WRONG_MARKET_DATA'))
                # The immutable inference row is keyed by its snapshot event ID.
                # Resolve that ID through the most recent stored snapshot.
                snap=ledger.last('snapshot:')
                if not snap or not isinstance(snap.get('values'),dict):
                    return envelope(dict(blocked,reason='SNAPSHOT_NOT_AVAILABLE'))
                event=snap['event_id']
                stored=ledger.get('infer:'+event)
                if (stored is None or stored['payload']!=latest or
                    latest['feature_hash']!=digest(snap['values'])):
                    return envelope(dict(blocked,reason='INFERENCE_SNAPSHOT_MISMATCH'))
                response=envelope(dict(status='INFERRED',ready=True,inference_id=event,result=latest))
                candidate=candidate_from_inference(response,expected_contract=contract)
                if candidate is None:
                    return envelope(dict(blocked,reason='MODEL_HOLD'))
                return envelope(dict(candidate_signal(candidate),status='RESEARCH_SIGNAL',
                    side=candidate.side,inference_id=candidate.inference_id,
                    feature_hash=candidate.feature_hash,stop_points=candidate.stop_points,
                    target_points=candidate.target_points,horizon_minutes=candidate.horizon_minutes,
                    pg_generation=state['generation'],order_authorized=False,
                    execution_permitted=False))
            except (KeyError,TypeError,ValueError,ResearchSignalBlocked):
                return envelope(dict(blocked,reason='INFERENCE_NOT_ELIGIBLE'))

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
            try:
                with lock:
                    s=snapshot_payload()
                    if not s.get('ready'):
                        app.state.auto_status='BLOCKED_DATA_OR_CIRCUIT'
                        app.state.order_pipeline_status='BLOCKED_DATA_OR_CIRCUIT'
                        app.state.order_pipeline_candidate_id=None
                        continue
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
                        j=journal(JournalRequest(inference_id=r['inference_id'],execution_permitted=False));app.state.auto_status=j['status']
                    else:
                        app.state.auto_status='BLOCKED_INFERENCE'
                        app.state.order_pipeline_status='BLOCKED_INFERENCE'
                        app.state.order_pipeline_candidate_id=None
            except Exception:
                ledger.trip('AUTO_SHADOW_FAILED')
                app.state.auto_status='BLOCKED_INTERNAL_ERROR'
                app.state.order_pipeline_status='BLOCKED_INTERNAL_ERROR'
                app.state.order_pipeline_candidate_id=None
    @asynccontextmanager
    async def lifespan(application):
        task=asyncio.create_task(auto_shadow_loop())
        try:yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):await task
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

