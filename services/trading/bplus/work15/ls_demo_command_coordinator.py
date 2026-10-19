"""Work15 DEMO command lifecycle coordinator; NO SDK or HTTP orders.

Provides a transport-injected integration seam for tests. External broker
transport remains absent, and no observed account snapshot authorizes orders.
Unknown outcomes are terminal for retries until independent reconciliation.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
@dataclass(frozen=True)
class Command:
    command_id:str
    tr:str
    contract:str
    payload:dict

class CommandBlocked(RuntimeError):pass

class DemoCommandCoordinator:
    TRS=("CIDBT00100","CIDBT00900","CIDBT01000")
    def __init__(self, fake_executor=None):
        self.fake_executor=fake_executor
        self.records={}
        self.kill=True
    def stage(self,c):
        if c.tr not in self.TRS or c.contract not in ("MNQZ26","MNQH27","MNQM27","MNQU27") or len(c.command_id)<16 or not isinstance(c.payload,dict):
            raise CommandBlocked("INVALID_COMMAND")
        digest=sha256(json.dumps([c.tr,c.contract,c.payload],sort_keys=True,default=str).encode()).hexdigest()
        old=self.records.get(c.command_id)
        if old is not None:
            if old["digest"]!=digest:
                self.kill=True
                raise CommandBlocked("IDEMPOTENCY_PAYLOAD_CONFLICT")
            return {"status":old["status"],"duplicate":True,"execution_permitted":False}
        self.records[c.command_id]={"digest":digest,"status":"STAGED_NOT_SENT","attempts":0}
        return {"status":"STAGED_NOT_SENT","duplicate":False,"execution_permitted":False}
    def run_fake_once(self,c,*,test_only=False):
        self.stage(c)
        state=self.records[c.command_id]
        if state["status"]!="STAGED_NOT_SENT":
            raise CommandBlocked("NEVER_AUTO_RETRY_UNKNOWN_OUTCOME")
        if not test_only or not callable(self.fake_executor):
            raise CommandBlocked("EXECUTOR_NOT_AVAILABLE")
        # Mark uncertainty BEFORE invoking any external callback.
        state["status"]="UNKNOWN_RECONCILIATION_REQUIRED"
        state["attempts"]+=1
        try:
            reply=self.fake_executor(c)
            if isinstance(reply,dict) and reply.get("fake_ack") is True:
                state["status"]="FAKE_ACK_NOT_FILL"
        except Exception:
            pass
        self.kill=True
        return {"status":state["status"],"attempts":state["attempts"],"orders_sent_real":0,
                "execution_permitted":False}
    def snapshot_gate(self,positions,orders,fills,account,clock,pagination):
        ready=all(v is True for v in (positions,orders,fills,account,clock,pagination))
        self.kill=True
        return {"read_snapshot_complete":ready,"execution_permitted":False}
