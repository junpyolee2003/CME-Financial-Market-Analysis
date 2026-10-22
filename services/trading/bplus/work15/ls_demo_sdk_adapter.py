"""Work15 P1/P2 LS DEMO transport wiring.

Order methods are implemented against official ProgramGarden SDK and are
DISABLED by default. A short-lived signed operating release plus the complete
broker/risk gates are required before even one SDK transmission.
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
    def __init__(self,journal:BrokerCommandJournal,session=None,event_sink=None,operational_admission=None):
        self.journal=journal
        self.session=session
        self.events_seen=[]
        self.event_sink=event_sink
        self.operational_admission=operational_admission
        self.event_failures=0
    async def _order(self,op,client_id,block):
        tr=ORDER_TRS[op]
        if self.operational_admission is not None:
            return await self.execute_with_attested_gate(
                op,client_id,block,gate=self.operational_admission)
        # Default research/SHADOW calls never transmit.
        self.journal.stage(client_id,tr,block.model_dump(mode="json") if hasattr(block,"model_dump") else {})
        raise DemoDisabled("BROKER_ORDER_TRANSPORT_FAIL_CLOSED")
    async def submit(self,client_id,block):return await self._order("NEW",client_id,block)
    async def amend(self,client_id,block):return await self._order("AMEND",client_id,block)
    async def cancel(self,client_id,block):return await self._order("CANCEL",client_id,block)

    async def execute_with_attested_gate(self,op,client_id,block,*,gate,timeout=25):
        """SDK transmission boundary: never used by research/SHADOW or read-only probes.

        Exact same SDK call as the official examples, but explicit multi-source
        proof is mandatory. An uncertain remote result is persisted BEFORE the
        network request and NEVER retried automatically.
        """
        from .ls_live_admission import verify_live_admission
        verify_live_admission(gate,op,block,self.journal)
        return await self._transmit_once(op,client_id,block,timeout=timeout)

    async def _transmit_once(self,op,client_id,block,*,timeout=25,vm_reserved=False):
        # Internal shared transport only. The public entry method above must
        # attest LiveAdmission; the exit-only supervisor independently checks
        # pinned signed protection consent and fresh reducing-position facts.
        if op not in ORDER_TRS:raise DemoDisabled('ORDER_OPERATION_UNSUPPORTED')
        if self.session is None:
            raise DemoDisabled("DEMO_SDK_SESSION_MISSING")
        if not isinstance(client_id,str) or len(client_id)<16:
            raise DemoDisabled("MISSING_UNIQUE_COMMAND_ID")
        if type(timeout) not in (int,float) or not 1<=timeout<=45:
            raise DemoDisabled("INVALID_BOUNDED_TIMEOUT")
        tr=ORDER_TRS[op]
        if not hasattr(block,"model_dump"):
            raise DemoDisabled("SDK_INPUT_MODEL_REQUIRED")
        data=block.model_dump(mode="python")
        if vm_reserved and op!='NEW':raise DemoDisabled('VM_ENTRY_RESERVATION_NEW_ONLY')
        if not vm_reserved:
            prev=self.journal.stage(client_id,tr,data)
            if prev!="STAGED_NOT_SENT":
                raise DemoDisabled("DUPLICATE_REMOTE_COMMAND_NEVER_RETRY")
        request=self.build_sdk_request(op,block)
        # Durable write happens before any potentially transmitting await.
        if vm_reserved:self.journal.consume_vm_reservation(client_id,data)
        else:self.journal.mark_uncertain(client_id)
        try:
            response=await asyncio.wait_for(request.req_async(),timeout=timeout)
            code=str(getattr(response,"rsp_cd",""))
            status=getattr(response,"status_code",None)
            block2=getattr(response,"block2",None)
            broker_no=str(getattr(block2,"OvrsFutsOrdNo","") or "")
            if status==200 and code=="00000" and broker_no:
                self.journal.record_reply(client_id,broker_no)
                state="BROKER_ACK_NOT_FILL"
            else:
                state="UNKNOWN_RECONCILIATION_REQUIRED"
        except Exception:
            state="UNKNOWN_RECONCILIATION_REQUIRED"
        finally:
            # Every transmission (including ACK and timeout) requires a fresh
            # broker reconciliation and a NEW operator release before another.
            self.journal.latch()
        return {"status":state,"transport_attempted":True,
                "broker_reconciliation_required":True,
                "execution_permitted":False}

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
                    if self.event_sink is not None:
                        self.event_sink(name,resp)
                    fresh=self.journal.event(name+":"+digest,digest)
                    if fresh:self.events_seen.append(name)
                    if fresh and callback:callback(name,resp)
                except Exception:
                    self.journal.latch()
                    self.event_failures+=1
            return receive
        for channel in TC_CHANNELS:
            getattr(getattr(real,channel)(),"on_"+channel.lower()+"_message")(wrapper(channel))
        await asyncio.sleep(seconds)
        return {"status":"TC_READONLY_OBSERVATION_COMPLETE" if not self.event_failures else "TC_RECEIPT_INTEGRITY_BLOCKED",
                "event_failure_count":self.event_failures,
                "counts":{n:self.events_seen.count(n) for n in TC_CHANNELS},
                "account_reconciled":False,"orders_sent":0,"execution_permitted":False}


