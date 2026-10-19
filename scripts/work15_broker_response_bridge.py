"""Single real read-only LS DEMO broker response connector (4 TR + TC).
Never creates orders or marks incomplete broker pages/account identity as authoritative.
Logs metadata only, no account numbers or raw SDK responses.
"""
from __future__ import annotations
import argparse,asyncio,json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from services.trading.ls_auth_probe import read_demo_credentials
from services.trading.bplus.work15.ls_full_paper_observation import gather
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal

async def run(contract:str,seconds:int,journal_path:Path,login_factory=None):
    key,secret=read_demo_credentials()
    if not key or not secret:
        raise ValueError("DEMO_CREDENTIALS_MISSING")
    if login_factory is None:
        from programgarden_finance import LS
        login_factory=LS
    session=login_factory()
    await asyncio.wait_for(session.async_login(
        appkey=key,appsecretkey=secret,paper_trading=True),timeout=30)
    date=datetime.now(ZoneInfo("America/Chicago")).strftime("%Y%m%d")
    journal=BrokerCommandJournal(journal_path)
    try:
        return await gather(session,contract,date,seconds,journal)
    finally:
        journal.close()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--contract",default="MNQZ26")
    p.add_argument("--seconds",type=int,default=8)
    p.add_argument("--journal",type=Path,
       default=Path("data/runtime/competition2026/work15_broker_command.sqlite"))
    x=p.parse_args()
    if not 3<=x.seconds<=30:
        raise SystemExit("BLOCKED_TC_OBSERVATION_WINDOW_INVALID")
    try:
        result=asyncio.run(run(x.contract,x.seconds,x.journal))
    except Exception as exc:
        result={"status":"BROKER_READ_CONNECTOR_BLOCKED",
          "error_class":type(exc).__name__,
          "execution_permitted":False,"orders_sent":0}
    print(json.dumps(result,ensure_ascii=False,default=str))
    return 0 if result.get("status")=="WORK15_P1_P2_REAL_READ_ONLY_BATCH" else 1

if __name__=="__main__":raise SystemExit(main())
