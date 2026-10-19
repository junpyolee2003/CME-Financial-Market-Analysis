"""Read-only, always-on LS DEMO OVC diagnostic receiver. Never calls Work15 observations/order endpoints.

On restart all partial bars are discarded. Output is metadata/candidate only;
a candidate is NOT an independently certified completed MNQ observation.
"""
import argparse
import asyncio
from datetime import datetime,timezone,timedelta
import json
import logging
import random
import websockets
import httpx
from services.trading.ls_mnq_history import fetch_page
from services.trading.bplus.work15.minute_chart_bridge import crosscheck
from services.trading.bplus.work15.market_evidence_bridge import stage_market_match
from services.trading.ls_mnq_ws_probe import read_demo_credentials,read_demo_token,subscription,DEMO_WS_URL
from services.trading.bplus.minute_diagnostics import MinuteDiagnostics

log=logging.getLogger("work15.Receiver")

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
        outcome=crosscheck(candidate,page["rows"],contract=contract,received_at=now())
        print(json.dumps({"event":"MINUTE_CHART_RECHECK","bar_close_time_utc":candidate["end_at"],**outcome}),flush=True)
    except (httpx.HTTPError,ValueError,KeyError,TypeError):
        print(json.dumps({"event":"MINUTE_CHART_RECHECK","status":"BLOCKED",
                          "reason":"CHART_RECHECK_FAILED","execution_permitted":False}),flush=True)

async def run(contract="MNQZ26"):
    d=MinuteDiagnostics(contract)
    retry=2
    while True:
        try:
            key,secret=read_demo_credentials()
            token=await asyncio.to_thread(read_demo_token,key,secret)
            if not token:
                raise RuntimeError("DEMO_TOKEN_UNAVAILABLE")
            async with websockets.connect(DEMO_WS_URL,open_timeout=15,close_timeout=3,
                                           ping_interval=20,ping_timeout=10,max_size=262144,
                                           proxy=None) as ws:
                await ws.send(json.dumps(subscription(token,contract)))
                d.connect(now());approved=False;last_end=None;last_received=now();rechecks=set()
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
                                if outcome["status"]=="REJECTED":
                                    log.warning("trade quarantined: %s",outcome["reason"])
                            # Unrecognized feed frames are never certified
                    except asyncio.TimeoutError:
                        pass
                    stamp=now()
                    if approved and (stamp-last_received).total_seconds()>30:
                        raise RuntimeError("FEED_SILENCE_RECONNECT")
                    end=stamp.replace(second=0,microsecond=0)
                    if last_end!=end and (stamp-end).total_seconds()>=4:
                        last_end=end
                        r=d.candidate(end,stamp)
                        print(json.dumps({"event":"MINUTE_DIAGNOSTIC",**r},ensure_ascii=False),flush=True)
                        if r.get("status")=="UNCERTIFIED_CANDIDATE":
                            try:
                                def read_chart():
                                    with httpx.Client(timeout=8,follow_redirects=False,trust_env=False) as client:
                                        return fetch_page(client,token,contract,None,"",12)
                                page=await asyncio.to_thread(read_chart)
                                checked=crosscheck(r,page["rows"],contract=contract,received_at=now())
                                print(json.dumps({"event":"MINUTE_CHART_CROSSCHECK",**checked}),flush=True)
                                if checked.get("status")=="MATCHED_RESEARCH_ONLY":
                                    # Independently persisted evidence for review,
                                    # never an executable Work15 bar.
                                    staged=stage_market_match(r,checked)
                                    print(json.dumps({"event":"MARKET_EVIDENCE_STAGED",**staged}),flush=True)
                                rechecks={t for t in rechecks if not t.done()}
                                if checked.get("reason")=="OVC_CHART_OHLCV_MISMATCH" and len(rechecks)<2:
                                    task=asyncio.create_task(delayed_chart_comparison(r,contract,token))
                                    rechecks.add(task)
                            except (httpx.HTTPError,ValueError,KeyError,TypeError):
                                print(json.dumps({"event":"MINUTE_CHART_CROSSCHECK","status":"BLOCKED",
                                    "reason":"CHART_READ_FAILED","execution_permitted":False}),flush=True)
                        # Do not POST /v1/observations: official clock attestation and
                        # verified contract roll remain missing, despite matching OHLCV.
                        # Bounded memory: restart each session after 2 hours.
                    if d.connected_at and (stamp-d.connected_at).total_seconds()>7200:
                        raise RuntimeError("BOUNDED_SESSION_RECONNECT")
        except asyncio.CancelledError:
            raise
        except (Exception,) as exc:
            # Only fixed classifications; never print credentials, raw frames or exception content.
            print(json.dumps({"status":"DISCONNECTED_FAIL_CLOSED","error_class":type(exc).__name__,
                              "execution_permitted":False}),flush=True)
        d.reset()
        await asyncio.sleep(min(retry,60))
        retry=min(retry*2,60)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--contract",choices=["MNQZ26"],default="MNQZ26")
    args=parser.parse_args()
    asyncio.run(run(args.contract))

if __name__=="__main__":
    main()
