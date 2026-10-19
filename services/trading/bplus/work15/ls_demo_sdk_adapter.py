"""Work15 P1/P2 LS DEMO transport wiring.

Order methods are implemented against official ProgramGarden SDK but stay
unconditionally DISABLED. No code path can submit until a separate audited
activation implementation is explicitly developed after broker reconciliation.
TC websocket can be used read-only with paper_trading=True.
"""
from __future__ import annotations
import asyncio,hashlib,json
from dataclasses import dataclass
from typing import Callable
from .ls_broker_command_journal import BrokerCommandJournal,JournalBlocked

class DemoDisabled(PermissionError):pass

ORDER_TRS={"NEW":"CIDBT00100","AMEND":"CIDBT00900","CANCEL":"CIDBT01000"}
TC_CHANNELS=("TC1","TC2","TC3")

class LSDEMOAdapter:
    def __init__(self,journal:BrokerCommandJournal,session=None):
        self.journal=journal
        self.session=session
        self.events_seen=[]
    async def _order(self,op,client_id,block):
        tr=ORDER_TRS[op]
        # The journal write is allowed, but SDK dispatch is not.
        self.journal.stage(client_id,tr,block.model_dump(mode="json") if hasattr(block,"model_dump") else {})
        raise DemoDisabled("BROKER_ORDER_TRANSPORT_FAIL_CLOSED")
    async def submit(self,client_id,block):return await self._order("NEW",client_id,block)
    async def amend(self,client_id,block):return await self._order("AMEND",client_id,block)
    async def cancel(self,client_id,block):return await self._order("CANCEL",client_id,block)
    def build_sdk_request(self,op,block):
        if op not in ORDER_TRS or self.session is None:raise DemoDisabled("SDK_ORDER_SESSION_MISSING")
        # Build only: exact SDK dispatch signature confirmed from official examples.
        return getattr(self.session.overseas_futureoption().order(),ORDER_TRS[op])(body=block)
    async def observe_tc(self,*,seconds=15,callback:Callable|None=None):
        if self.session is None:raise DemoDisabled("PAPER_SESSION_MISSING")
        if type(seconds) not in (int,float) or not 0<seconds<=90:raise ValueError("BOUNDED_OBSERVATION_REQUIRED")
        real=self.session.overseas_futureoption().real()
        await real.connect()
        def wrapper(name):
            def receive(resp):
                # No raw frames, account IDs, user IDs, or client keys printed.
                body=getattr(resp,"body",None)
                order_no=str(getattr(body,"ordr_no","") or "")
                safe_fields=("ordr_no","orgn_ordr_no","is_cd","ordr_tm","ordr_ccd",
                             "ordr_q","cnfr_q","rfsl_cd","ccls_no","ccls_tm","ccls_q","ccls_prc")
                identity=[name]+[str(getattr(body,k,"") or "") for k in safe_fields]
                digest=hashlib.sha256(json.dumps(identity,separators=(",",":")).encode()).hexdigest()
                try:
                    fresh=self.journal.event(name+":"+digest,digest)
                    if fresh:self.events_seen.append(name)
                    if fresh and callback:callback(name,resp)
                except JournalBlocked:
                    self.journal.latch()
            return receive
        for channel in TC_CHANNELS:
            getattr(real,channel)().__getattribute__("on_"+channel.lower()+"_message")(wrapper(channel))
        await asyncio.sleep(seconds)
        return {"status":"TC_READONLY_OBSERVATION_COMPLETE","counts":{n:self.events_seen.count(n) for n in TC_CHANNELS},
                "account_reconciled":False,"orders_sent":0,"execution_permitted":False}
