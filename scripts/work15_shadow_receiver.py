"""Existing LS DEMO OVC receiver and fail-closed completed-minute ingestion.

The existing receiver is the sole OAuth issuer. o3103 remains a diagnostic
comparison; OVC admission requires explicit clock/contract/continuity checks.
No order endpoint is called by this process.
"""
import argparse
import asyncio
from datetime import datetime,timezone,timedelta
import json
import logging
import random
import sqlite3
import os
from pathlib import Path
import websockets
import httpx
from services.trading.ls_mnq_history import fetch_page,HistoryError
from services.trading.bplus.work15.minute_chart_bridge import crosscheck
from services.trading.bplus.work15.chart_source import stage_chart_page
from services.trading.bplus.work15.market_evidence_bridge import stage_market_match
from services.trading.ls_mnq_ws_probe import read_demo_credentials,read_demo_token,subscription,DEMO_WS_URL
from services.trading.bplus.minute_diagnostics import MinuteDiagnostics
from services.trading.bplus.work15.ovc_primary import observation,ObservationOutbox,research_clock_assessment
from services.trading.bplus.work15.research_minute_store import stage as stage_research_minute
from services.trading.bplus.work15.shared_demo_token import publish,token_path,consume

log=logging.getLogger("work15.Receiver")
ROOT=Path(__file__).resolve().parents[1]
TOKEN_PATH=token_path(ROOT)

async def primary_observation(candidate,contract,token):
    """Runs outside the WS receive loop: HTTP must never delay tick receipt."""
    if os.environ.get('WORK15_OVC_PRIMARY')!='1':return
    outbox=None
    stage='MASTER_HTTP_REQUEST'
    try:
        async with httpx.AsyncClient(timeout=8,follow_redirects=False,trust_env=False) as client:
            reply=await client.post('https://openapi.ls-sec.co.kr:8080/overseas-futureoption/market-data',
                headers={'authorization':'Bearer '+token,'content-type':'application/json; charset=UTF-8',
                         'tr_cd':'o3105','tr_cont':'N','tr_cont_key':''},
                json={'o3105InBlock':{'symbol':contract.ljust(8)}})
            stage='MASTER_RESPONSE_DECODE'
            meta_received=now();data=reply.json()
            if reply.status_code!=200 or str(data.get('rsp_cd','')) not in ('0','0000','00000'):
                raise ValueError('MNQ_MASTER_READ_FAILED')
            stage='OVC_OBSERVATION_VALIDATION'
            row=observation(candidate,data['o3105OutBlock'],master_received_at=meta_received,now=now())
            stage='OUTBOX_OPEN'
            outbox=ObservationOutbox(TOKEN_PATH.parent/'work15_ovc_outbox.sqlite')
            stage='OUTBOX_STAGE'
            outbox.stage(row)
            api_token=os.environ.get('WORK15_SERVICE_TOKEN','')
            if len(api_token)<32:raise ValueError('AI_RECEIVER_AUTH_NOT_CONFIGURED')
            for key,pending in outbox.pending():
                stage='AI_OBSERVATION_POST'
                result=await client.post('http://127.0.0.1:8765/v1/observations',
                    headers={'Authorization':'Bearer '+api_token},
                    json={'observations':[pending],'execution_permitted':False})
                stage='AI_OBSERVATION_RESPONSE'
                body=result.json()
                if result.status_code!=200 or body.get('status')!='OBSERVATIONS_STORED':
                    print(json.dumps({'event':'OVC_PRIMARY_INGEST','status':'BLOCKED',
                        'http_status':result.status_code,'blockers':body.get('blockers',[]),
                        'execution_permitted':False}),flush=True)
                    break
                stage='OUTBOX_DELIVERY_ACK'
                outbox.delivered(key)
                print(json.dumps({'event':'OVC_PRIMARY_INGEST','status':'OBSERVATIONS_STORED',
                    'contract':contract,'start_at':pending['start_at'],'execution_permitted':False}),flush=True)
    except Exception as exc:
        # Never emit remote response bodies, raw exceptions, tokens or identifiers.
        # A stage name and exception class make diagnostics actionable without secrets.
        # Emit only known static validation codes from our own module, never
        # arbitrary upstream HTTP/SDK exception strings or response bodies.
        safe_codes={
            'MNQ_CME_MASTER_MISMATCH','MNQ_MASTER_TICK_MISMATCH',
            'MNQ_MASTER_TICK_FORMAT_INVALID','MNQ_LISTED_EXPIRY_MISMATCH',
            'MNQ_LISTED_EXPIRY_FORMAT_INVALID','MNQ_FINAL_TRADE_DATE_FORMAT_INVALID',
            'MNQ_EXPIRY_OR_ROLL_REQUIRES_REVIEW','MNQ_MASTER_STALE',
            'EXACT_MNQ_REQUIRED','COMPLETE_OVC_MINUTE_REQUIRED',
            'OVC_MINUTE_BOUNDARY_INVALID','OVC_MINUTE_NOT_FRESH',
            'OVC_DUAL_CLOCK_CHECKS_INCOMPLETE','OVC_VOLUME_CONTINUITY_REQUIRED',
            'OVC_SEALED_MINUTE_CONFLICT','MNQ_MASTER_READ_FAILED',
            'AI_RECEIVER_AUTH_NOT_CONFIGURED',
        }
        reason=str(exc) if type(exc) is ValueError and str(exc) in safe_codes else 'PRIMARY_RECEIVER_FAILED'
        print(json.dumps({'event':'OVC_PRIMARY_INGEST','status':'BLOCKED',
                          'reason':reason,'failure_stage':stage,
                          'error_class':type(exc).__name__,'execution_permitted':False}),flush=True)
    finally:
        if outbox:outbox.close()

async def compare_candidate(candidate,contract,token):
    # Retain exact OHLCV crosscheck as diagnostics, independent of the OVC
    # source policy. Never accept a mismatching chart as an OVC observation.
    try:
        def read_chart():
            with httpx.Client(timeout=8,follow_redirects=False,trust_env=False) as client:
                return fetch_page(client,token,contract,None,'',12)
        page=await asyncio.to_thread(read_chart)
        # o3103 is a separate research chart source, not a replacement for
        # the OVC tick observation and never an authority to place orders.
        try:
            staged=stage_chart_page(page['rows'],contract,now())
            print(json.dumps({'event':'O3103_CHART_SOURCE',**staged}),flush=True)
        except (ValueError,KeyError,TypeError,sqlite3.Error) as exc:
            # Research chart staging must never interrupt the OVC stream,
            # overwrite the original observation, or mask crosscheck logs.
            print(json.dumps({'event':'O3103_CHART_SOURCE','status':'BLOCKED',
                'reason':'CHART_STAGING_FAILED','error_class':type(exc).__name__,
                'sqlite_error_name':getattr(exc,'sqlite_errorname',None) if isinstance(exc,sqlite3.Error) else None,
                'sqlite_error_code':getattr(exc,'sqlite_errorcode',None) if isinstance(exc,sqlite3.Error) else None,
                'execution_permitted':False}),flush=True)
        checked=crosscheck(candidate,page['rows'],contract=contract,received_at=now())
        print(json.dumps({'event':'MINUTE_CHART_CROSSCHECK',**checked}),flush=True)
        if checked.get('status')=='MATCHED_RESEARCH_ONLY':stage_market_match(candidate,checked)
        if checked.get('reason')=='OVC_CHART_OHLCV_MISMATCH':
            await delayed_chart_comparison(candidate,contract,token)
    except Exception as exc:
        print(json.dumps({'event':'MINUTE_CHART_CROSSCHECK','status':'BLOCKED',
            'reason':str(exc) if isinstance(exc,HistoryError) else 'CHART_READ_FAILED','error_class':type(exc).__name__,'execution_permitted':False}),flush=True)

def now():
    return datetime.now(timezone.utc)

async def delayed_chart_comparison(candidate, contract, token):
    # Delayed chart may revise its latest bar; compare without blocking tick receiver.
    await asyncio.sleep(15)
    def read_chart():
        with httpx.Client(timeout=8,follow_redirects=False,trust_env=False) as client:
            return fetch_page(client,token,contract,None,"",12)
    try:
        page=await asyncio.to_thread(read_chart)
        outcome=crosscheck(candidate,page["rows"],contract=contract,received_at=now(),max_age_seconds=120)
        print(json.dumps({"event":"MINUTE_CHART_RECHECK","bar_close_time_utc":candidate["end_at"],**outcome}),flush=True)
        if outcome.get('status')=='MATCHED_RESEARCH_ONLY':stage_market_match(candidate,outcome)
    except (httpx.HTTPError,ValueError,KeyError,TypeError):
        print(json.dumps({"event":"MINUTE_CHART_RECHECK","status":"BLOCKED",
                          "reason":"CHART_RECHECK_FAILED","execution_permitted":False}),flush=True)

async def run(contract="MNQZ26"):
    d=MinuteDiagnostics(contract,strict_clock=os.environ.get('WORK15_OVC_PRIMARY')=='1')
    research_d=MinuteDiagnostics(contract,strict_clock=False)
    print(json.dumps({'event':'RECEIVER_RUNTIME','source':str(Path(__file__).resolve()),
        'shared_token_file':str(TOKEN_PATH),'ovc_primary_enabled':d.strict_clock,
        'execution_permitted':False}),flush=True)
    retry=2
    while True:
        try:
            # Check the actual service mount namespace before OAuth issuance.
            # Never loop issuing tokens when the shared token cannot be written.
            import tempfile
            TOKEN_PATH.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            fd,probe=tempfile.mkstemp(dir=TOKEN_PATH.parent,prefix='.write_probe_')
            os.close(fd);os.unlink(probe)
            key,secret=read_demo_credentials()
            try:
                token,expiry=consume(TOKEN_PATH)
            except ValueError as exc:
                if str(exc) not in ('SHARED_DEMO_TOKEN_FILE_MISSING','SHARED_DEMO_TOKEN_EXPIRED'):raise
                token=await asyncio.to_thread(read_demo_token,key,secret,
                    on_token=lambda value,expiry:publish(TOKEN_PATH,value,expiry))
                if token:token,expiry=consume(TOKEN_PATH)
            if not token:
                raise RuntimeError("DEMO_TOKEN_UNAVAILABLE")
            async with websockets.connect(DEMO_WS_URL,open_timeout=15,close_timeout=3,
                                           ping_interval=20,ping_timeout=10,max_size=262144,
                                           proxy=None) as ws:
                await ws.send(json.dumps(subscription(token,contract)))
                d.connect(now());research_d.connect(now());approved=False;last_end=None;last_received=now();rechecks=set();last_rejection_log=0.
                print(json.dumps({"status":"CONNECTED_UNVERIFIED","contract":contract,"execution_permitted":False}),flush=True)
                retry=2
                while True:
                    try:
                        raw=await asyncio.wait_for(ws.recv(),timeout=5)
                        stamp=now()
                        try:frame=json.loads(raw)
                        except (ValueError,TypeError):
                            raise RuntimeError("MALFORMED_FRAME")
                        if not isinstance(frame,dict):raise RuntimeError("MALFORMED_FRAME")
                        head=frame.get("header") or {}
                        if not isinstance(head,dict):raise RuntimeError("MALFORMED_HEADER")
                        code=head.get("rsp_cd")
                        if code is not None:
                            if str(code).strip() not in ("0","0000","00000"):
                                raise RuntimeError("OVC_SUBSCRIPTION_REJECTED")
                            approved=True
                            print(json.dumps({"status":"SUBSCRIBED_NO_TRADE_ATTESTATION","execution_permitted":False}),flush=True)
                        elif approved:
                            body=frame.get("body")
                            if head.get("tr_cd")=="OVC" and isinstance(body,dict) and "curpr" in body:
                                outcome=d.add(frame,stamp);last_received=stamp
                                assessment=research_clock_assessment(frame,contract)
                                if assessment['research_usable']:
                                    research_d.add(frame,stamp)
                                if outcome["status"]=="REJECTED" and stamp.timestamp()-last_rejection_log>=10:
                                    log.warning("trade quarantined: %s",outcome["reason"])
                                    if outcome["reason"]=="OVC_EXCHANGE_KOREA_CLOCK_DISAGREEMENT":
                                        # Allow same-minute +/-1s as research evidence only.
                                        # Never alter MinuteDiagnostics or primary receipt admission.
                                        assessment=research_clock_assessment(frame,contract)
                                        if assessment["research_usable"]:
                                            print(json.dumps({"event":"OVC_RESEARCH_CLOCK_TOLERATED",
                                                "contract":contract,
                                                "received_at":stamp.isoformat(),
                                                **assessment}),flush=True)
                                        # Print an aggregate immediately, before a socket reconnect
                                        # resets MinuteDiagnostics and erases in-memory evidence.
                                        bucket=stamp.replace(second=0,microsecond=0)
                                        counts=dict(d.clock_skew_counts.get(bucket,{}))
                                        print(json.dumps({"event":"OVC_CLOCK_SKEW_AGGREGATE",
                                            "bar_minute_utc":bucket.isoformat(),
                                            "clock_skew_seconds_counts":counts,
                                            "clock_skew_boundary_counts":dict(d.clock_boundary_counts.get(bucket,{})),
                                            "execution_permitted":False}),flush=True)
                                    last_rejection_log=stamp.timestamp()
                            # Unrecognized feed frames are never certified
                    except asyncio.TimeoutError:
                        pass
                    stamp=now()
                    if stamp.timestamp()>=expiry-300:
                        raise RuntimeError("SHARED_TOKEN_REFRESH_DUE")
                    if approved and (stamp-last_received).total_seconds()>30:
                        raise RuntimeError("FEED_SILENCE_RECONNECT")
                    end=stamp.replace(second=0,microsecond=0)
                    if last_end!=end and (stamp-end).total_seconds()>=4:
                        last_end=end
                        r=d.candidate(end,stamp)
                        print(json.dumps({"event":"MINUTE_DIAGNOSTIC",**r},ensure_ascii=False),flush=True)
                        # Distinct research clock policy. Never post these to the
                        # strict LS_DEMO observation API or to broker admission.
                        research_candidate=research_d.candidate(end,stamp)
                        if research_candidate.get('status')=='UNCERTIFIED_CANDIDATE':
                            try:
                                staged=stage_research_minute(research_candidate)
                            except (OSError,sqlite3.Error,ValueError,KeyError,TypeError):
                                staged={"status":"RESEARCH_MINUTE_STORAGE_FAILED","execution_permitted":False}
                            print(json.dumps({"event":"RESEARCH_MINUTE",**staged}),flush=True)
                        if r.get("status")=="UNCERTIFIED_CANDIDATE":
                            rechecks={t for t in rechecks if not t.done()}
                            if len(rechecks)<4:
                                rechecks.add(asyncio.create_task(primary_observation(r,contract,token)))
                                rechecks.add(asyncio.create_task(compare_candidate(r,contract,token)))
                        # Bounded memory: restart each session after 2 hours.
                    if d.connected_at and (stamp-d.connected_at).total_seconds()>7200:
                        raise RuntimeError("BOUNDED_SESSION_RECONNECT")
        except asyncio.CancelledError:
            raise
        except (Exception,) as exc:
            # Only fixed classifications; never print credentials, raw frames or exception content.
            failed_path=getattr(exc,'filename',None)
            token_file_error=(isinstance(exc,OSError) and failed_path is not None
                              and Path(failed_path).parent==TOKEN_PATH.parent)
            # Emit only explicitly enumerated internal reasons; never include
            # exception strings from SDK/network libraries or raw provider data.
            known_runtime_reasons={
                'MALFORMED_FRAME','MALFORMED_HEADER','OVC_SUBSCRIPTION_REJECTED',
                'SHARED_TOKEN_REFRESH_DUE','FEED_SILENCE_RECONNECT',
                'BOUNDED_SESSION_RECONNECT','DEMO_TOKEN_UNAVAILABLE',
            }
            disconnect_reason=(str(exc) if type(exc) is RuntimeError
                               and str(exc) in known_runtime_reasons
                               else 'UNCLASSIFIED_DISCONNECT')
            print(json.dumps({"status":"DISCONNECTED_FAIL_CLOSED",
                              "disconnect_reason":disconnect_reason,
                              "error_class":type(exc).__name__,
                              "file_role":"SHARED_DEMO_TOKEN" if token_file_error else None,
                              "file_path":str(TOKEN_PATH) if token_file_error else None,
                              "errno":exc.errno if isinstance(exc,OSError) else None,
                              "execution_permitted":False}),flush=True)
        d.reset();research_d.reset()
        await asyncio.sleep(min(retry,60))
        retry=min(retry*2,60)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--contract",choices=["MNQZ26"],default="MNQZ26")
    args=parser.parse_args()
    asyncio.run(run(args.contract))

if __name__=="__main__":
    main()

