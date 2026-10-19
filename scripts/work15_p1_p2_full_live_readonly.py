"""P1/P2 full one-shot DEMO read-only four-TR + TC observation.

Never issues an order. Raw broker frames, account identifiers and credentials
are not written to stdout.
"""
import argparse,asyncio,json
from datetime import datetime
from zoneinfo import ZoneInfo
from services.trading.ls_auth_probe import read_demo_credentials
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal
from services.trading.bplus.work15.ls_full_paper_observation import gather
async def run(args):
    key,secret=read_demo_credentials()
    if not key or not secret:raise RuntimeError("MISSING_DEMO_CREDENTIALS")
    from programgarden_finance import LS
    session=LS()
    logged=await asyncio.wait_for(session.async_login(appkey=key,appsecretkey=secret,paper_trading=True),timeout=30)
    if logged is False:raise RuntimeError("DEMO_AUTH_REJECTED")
    journal=BrokerCommandJournal(args.journal)
    try:return await gather(session,args.contract,args.date,args.seconds,journal)
    finally:journal.close()
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--contract",default="MNQZ26")
    p.add_argument("--date",default=datetime.now(ZoneInfo("America/Chicago")).strftime("%Y%m%d"))
    p.add_argument("--seconds",type=int,default=25)
    p.add_argument("--journal",default="data/runtime/competition2026/work15_demo_observation.sqlite")
    args=p.parse_args()
    if not 1<=args.seconds<=90:p.error("seconds range 1..90")
    try: result=asyncio.run(run(args))
    except Exception as exc: result={"status":"FULL_BROKER_READ_BLOCKED",
        "error_class":type(exc).__name__,"orders_sent":0,"execution_permitted":False}
    print(json.dumps(result,indent=2,ensure_ascii=False))
if __name__=="__main__":main()
