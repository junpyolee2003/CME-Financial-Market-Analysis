"""LS DEMO OVC -> contemporaneous o3103 5m -> existing frozen PriceForward.

Finite duration by default; --continuous explicitly runs until Ctrl+C. Only
DEMO-named credentials, OVC subscription and existing chart TR are supported.
"""
import argparse
import asyncio
from datetime import datetime,timezone,timedelta
import json
from pathlib import Path
import time
import httpx
import websockets
from websockets.exceptions import WebSocketException
from services.trading.ls_auth_probe import read_demo_credentials
from services.trading.ls_mnq_ws_probe import DEMO_WS_URL,subscription,read_demo_token
from services.trading.ls_mnq_history import fetch_page
from services.trading.bplus.integration.live_bars import LiveBars,floor5,confirm_chart
from services.trading.bplus.integration.live_forward import RunJournal,ForwardSink,writer_lock


def now_utc():
    return datetime.now(timezone.utc)


async def run(sink,*,credentials,duration=900,continuous=False,connect=None,chart_reader=None,clock=now_utc):
    """Serial market-event processing, bounded reconnect and no background orders.

    Injectable transport/clock only for offline tests. CLI pins the DEMO URL.
    Chart I/O yields to a separate receiver task, so it cannot drop OVC ticks.
    A bounded queue overflow forces disconnect; no silent lossy deque.
    """
    connect=connect or websockets.connect
    if type(duration) is not int or not 1<=duration<=86400 or type(continuous) is not bool:
        raise ValueError('BOUNDED_DURATION_OR_EXPLICIT_CONTINUOUS_REQUIRED')
    bars=LiveBars(sink.contract);journal=sink.journal
    deadline=float('inf') if continuous else time.monotonic()+duration
    attempts=0;committed=0;trades=0;stopped=False
    with httpx.Client(timeout=8,follow_redirects=False,trust_env=False) as client:
        while time.monotonic()<deadline:
            persisting=False
            key,secret=credentials()
            token=await asyncio.to_thread(read_demo_token,key,secret,client)
            if token is None:
                journal.append('BLOCKED_EXTERNAL',reason='DEMO_TOKEN_UNAVAILABLE')
                return {'status':'BLOCKED_EXTERNAL','reason':'DEMO_TOKEN_UNAVAILABLE','new_observations':committed}
            try:
                async with connect(DEMO_WS_URL,open_timeout=15,close_timeout=3,ping_interval=10,
                        ping_timeout=5,max_size=256*1024,proxy=None) as socket:
                    await socket.send(json.dumps(subscription(token,sink.contract)))
                    connected_at=clock()
                    queue=asyncio.Queue(maxsize=50000)
                    async def receive():
                        while True:
                            raw=await socket.recv();received=clock()
                            try:frame=json.loads(raw)
                            except (ValueError,TypeError):
                                frame={'_invalid':True}
                            if not isinstance(frame,dict):
                                frame={'_invalid':True}
                            # queue.put_nowait overflow ends reader; no swallowed events
                            queue.put_nowait((frame,received))
                    reader=asyncio.create_task(receive())
                    ready=False;retry_at={};finalized=set();reported=set();bars.disconnect()
                    journal.append('CONNECTING',contract=sink.contract)
                    try:
                        while time.monotonic()<deadline:
                            if reader.done():
                                reader.result()
                                raise ValueError('RECEIVER_STOPPED')
                            try:
                                frame,received=await asyncio.wait_for(queue.get(),timeout=.25)
                                h=frame.get('header',{}) if isinstance(frame,dict) else {}
                                body=frame.get('body',{}) if isinstance(frame,dict) else {}
                                if not isinstance(h,dict) or not isinstance(body,dict):
                                    bars.fault(received,'MALFORMED_FRAME');continue
                                response_code=h.get('rsp_cd',body.get('rsp_cd'))
                                if response_code is not None:
                                    if str(response_code).strip() not in ('0','0000','00000'):
                                        raise ValueError('OVC_SUBSCRIPTION_REJECTED')
                                    if not ready:
                                        ready=True;bars.connect(received);journal.append('CONNECTED',at=received.isoformat())
                                if str(h.get('tr_cd','')).upper()=='OVC' and isinstance(body,dict) and 'curpr' in body:
                                    if not ready:
                                        ready=True;bars.connect(received);journal.append('CONNECTED',at=received.isoformat())
                                    outcome=bars.add(frame,received)
                                    if outcome['status']=='ACCEPTED':trades+=1
                                    elif outcome['status']=='QUARANTINED' and (floor5(received),outcome['reason']) not in reported:
                                        reported.add((floor5(received),outcome['reason']))
                                        journal.append('EVENT_QUARANTINED',reason=outcome['reason'])
                                elif frame.get('_invalid'):
                                    bars.fault(received,'MALFORMED_FRAME')
                            except asyncio.TimeoutError:
                                pass
                            now=clock()
                            if not ready and (now-connected_at).total_seconds()>20:
                                raise ValueError('OVC_RECEIVE_SILENCE')
                            if ready and (now-(bars.last_received or bars.epoch)).total_seconds()>20:
                                raise ValueError('OVC_RECEIVE_SILENCE')
                            end=floor5(now)
                            age=(now-end).total_seconds()
                            if not ready or age<3 or age>50 or end in finalized or now<retry_at.get(end,now):
                                continue
                            try:
                                diagnostic=bars.window(end,now)
                            except ValueError as exc:
                                # May be waiting for a post-close event. No REST calls for invalid windows.
                                if (end,str(exc)) not in reported:
                                    reported.add((end,str(exc)))
                                    journal.append('BAR_SKIPPED',close_time=end.isoformat(),reason=str(exc))
                                continue
                            retry_at[end]=now+timedelta(seconds=5)
                            try:
                                page=await asyncio.to_thread(chart_reader or fetch_page,client,token,sink.contract,None,'',12)
                                received_chart=clock()
                                # Process every queued tick before deciding: a gap/conflict during REST
                                # invalidates the candidate, including its boundary counter check.
                                while not queue.empty():
                                    pending,received=queue.get_nowait()
                                    if isinstance(pending,dict) and pending.get('header',{}).get('tr_cd')=='OVC' and 'curpr' in pending.get('body',{}):
                                        outcome=bars.add(pending,received)
                                        if outcome['status']=='ACCEPTED':trades+=1
                                        elif outcome['status']=='QUARANTINED' and (floor5(received),outcome['reason']) not in reported:
                                            reported.add((floor5(received),outcome['reason']))
                                            journal.append('EVENT_QUARANTINED',reason=outcome['reason'])
                                    elif isinstance(pending,dict) and pending.get('_invalid'):
                                        bars.fault(received,'MALFORMED_FRAME')
                                    elif isinstance(pending,dict) and str(pending.get('header',{}).get('rsp_cd','0')) not in ('0','0000','00000'):
                                        bars.fault(received,'SUBSCRIPTION_ERROR')
                                if reader.done():
                                    reader.result()
                                diagnostic=bars.window(end,received_chart)
                                candidate=confirm_chart(page['rows'],contract=sink.contract,end=end,
                                    received_at=received_chart,diagnostic=diagnostic)
                            except (httpx.HTTPError,ValueError,KeyError,TypeError) as exc:
                                journal.append('BAR_QUARANTINED',close_time=end.isoformat(),reason='CHART_OR_STREAM_CONFIRMATION_FAILED')
                                continue
                            # Persistence/observe errors are deliberately outside retry handlers.
                            persisting=True
                            try:
                                result=sink.deliver(candidate)
                            except Exception as exc:
                                journal.append('DELIVERY_BLOCKED',close_time=end.isoformat(),error_type=type(exc).__name__,
                                    reason='NO_AUTOMATIC_OBSERVE_RETRY')
                                raise
                            persisting=False
                            committed+=result['status']=='COMMITTED'
                            finalized.add(end);bars.finalized=end
                            retry_at={k:v for k,v in retry_at.items() if now-k<timedelta(hours=1)}
                            finalized={k for k in finalized if now-k<timedelta(hours=1)}
                            reported={k for k in reported if now-k[0]<timedelta(hours=1)}
                            print(json.dumps({'bar_closed_at':end.isoformat(),**result}),flush=True)
                    finally:
                        reader.cancel()
                        await asyncio.gather(reader,return_exceptions=True)
            except (OSError,TimeoutError,WebSocketException,asyncio.QueueFull) as exc:
                if persisting:
                    raise
                bars.disconnect();attempts+=1
                journal.append('DISCONNECTED',reason='NETWORK_TIMEOUT_OR_QUEUE_OVERFLOW',attempt=attempts)
            except ValueError as exc:
                # Only fixed transport-state exceptions are reconnectable.
                if str(exc) not in ('OVC_RECEIVE_SILENCE','OVC_SUBSCRIPTION_REJECTED','RECEIVER_STOPPED'):
                    raise
                bars.disconnect();attempts+=1
                journal.append('DISCONNECTED',reason=str(exc),attempt=attempts)
            if time.monotonic()<deadline:
                await asyncio.sleep(min(30,2**min(attempts,5),max(0,deadline-time.monotonic())))
    journal.append('STOPPED',reason='BOUNDED_WINDOW_ENDED',accepted_events=trades,new_observations=committed)
    return {'status':'COMPLETED_BOUNDED','accepted_events':trades,'new_observations':committed,
        'actual_source_e2e_accepted':False,'execution_permitted':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ledger',required=True);p.add_argument('--state',required=True)
    p.add_argument('--expected-policy-hash',required=True);p.add_argument('--contract')
    p.add_argument('--news-inbox');p.add_argument('--env-file',default='.env')
    p.add_argument('--duration-seconds',type=int,default=900);p.add_argument('--continuous',action='store_true')
    a=p.parse_args()
    try:
        paths=[Path(v).resolve() for v in (a.ledger,a.state,a.news_inbox,a.env_file) if v]
        if len(set(paths))!=len(paths):
            raise ValueError('INPUT_AND_OUTPUT_PATHS_MUST_BE_DISTINCT')
        with writer_lock(a.ledger):
            journal=RunJournal(a.state)
            sink=ForwardSink(a.ledger,journal,expected_hash=a.expected_policy_hash,contract=a.contract,news_path=a.news_inbox)
            result=asyncio.run(run(sink,credentials=lambda:read_demo_credentials(a.env_file),
                duration=a.duration_seconds,continuous=a.continuous))
            print(json.dumps(result,sort_keys=True))
            return 2 if result['status']=='BLOCKED_EXTERNAL' else 0
    except KeyboardInterrupt:
        print(json.dumps({'status':'STOPPED_BY_USER','partial_bar_discarded':True,'execution_permitted':False}));return 0
    except Exception as exc:
        # Never output exception strings/HTTP bodies, tokens or subscription frames.
        print(json.dumps({'status':'BLOCKED','error_type':type(exc).__name__,
            'reason':'CHECK_POLICY_LEDGER_AND_CAPTURE_STATE_NO_AUTOMATIC_REPAIR','execution_permitted':False}));return 2


if __name__=='__main__':
    raise SystemExit(main())
