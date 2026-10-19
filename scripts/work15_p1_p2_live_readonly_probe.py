"""One bounded DEMO read-only broker observation, never calls CIDBT order TRs.

Combines orders/fills account inquiry and TC1/TC2/TC3 paper websocket in one
authenticated session. Prints *only* approved metadata; raw account and
user identifiers never enter stdout. A zero event count does not certify TC.
"""
from __future__ import annotations
import argparse,asyncio,json
from datetime import datetime
from zoneinfo import ZoneInfo
from services.trading.ls_auth_probe import read_demo_credentials
from scripts.work15_readonly_orders_fills import blocks,classify_no_data,ALLOWED
from services.trading.bplus.work15.ls_broker_read_adapter import summarize_broker_read
from services.trading.bplus.work15.ls_demo_sdk_adapter import LSDEMOAdapter
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal

async def inspect(session,contract,date,seconds,journal):
    bs=blocks(contract,date)
    adapter=LSDEMOAdapter(journal,session)
    async def read():
        out=[]
        for tr in ALLOWED:
            try:
                resp=await asyncio.wait_for(
                    getattr(session.overseas_futureoption().accno(),tr)(bs[tr]).req_async(),
                    timeout=65)
                data=resp.model_dump(mode="python") if hasattr(resp,"model_dump") else resp
                meta=summarize_broker_read(tr,data)
                meta.update(classify_no_data(tr,data))
                out.append(meta)
            except Exception as exc:
                out.append({"tr":tr,"status":"READ_FAILED","error_class":type(exc).__name__,
                            "broker_specific_read_verified":False})
            await asyncio.sleep(1)
        return out
    # Do not turn websocket errors into account read successes; both tasks are bounded.
    tc_task=asyncio.create_task(adapter.observe_tc(seconds=seconds))
    orders=await read()
    try:tc=await asyncio.wait_for(tc_task,timeout=seconds+15)
    except Exception as exc:
        tc={"status":"TC_READ_FAILED","error_class":type(exc).__name__,
            "counts":{"TC1":0,"TC2":0,"TC3":0}}
    return {"status":"LS_DEMO_READONLY_INTEGRATED_OBSERVATION",
            "orders_fills":orders,"tc":tc,
            "positions_verified":False,"cash_verified":False,
            "broker_account_reconciled":False,
            "unknown_commands":journal.state()["unknown_count"],
            "orders_sent":0,"execution_permitted":False}

async def run(args):
    key,secret=read_demo_credentials()
    if not key or not secret:raise ValueError("DEMO_CREDENTIALS_MISSING")
    from programgarden_finance import LS
    session=LS()
    ok=await asyncio.wait_for(
        session.async_login(appkey=key,appsecretkey=secret,paper_trading=True),timeout=30)
    if ok is False:raise ValueError("DEMO_LOGIN_REJECTED")
    journal=BrokerCommandJournal(args.journal)
    try:return await inspect(session,args.contract,args.date,args.seconds,journal)
    finally:journal.close()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--contract",default="MNQZ26")
    p.add_argument("--date",default=datetime.now(ZoneInfo("America/Chicago")).strftime("%Y%m%d"))
    p.add_argument("--seconds",type=int,default=25)
    p.add_argument("--journal",default="data/runtime/competition2026/work15_demo_observation.sqlite")
    args=p.parse_args()
    if not 1<=args.seconds<=90:p.error("seconds must be 1..90")
    try:result=asyncio.run(run(args))
    except Exception as exc:
        result={"status":"READONLY_OBSERVATION_BLOCKED","error_class":type(exc).__name__,
                "orders_sent":0,"execution_permitted":False}
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
