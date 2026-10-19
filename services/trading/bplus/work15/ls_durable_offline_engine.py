"""P2 consolidated, offline-only durable simulator with locked atomic checkpoints.

NO LS SDK, network, order transport, model, frozen ledger or ProgramGarden access.
Every reopening latches kill and demands external broker reconciliation. This
supports DRY-RUN testing only; no function can enable broker execution.
"""
from __future__ import annotations
import fcntl
import os
import tempfile
from pathlib import Path
from typing import Callable

from services.trading.bplus.risk import AccountRisk
from .ls_offline_execution import OfflineExecution, SimulationBlocked
from .ls_restart_risk import checkpoint, restore, restore_risk, risk_admission

class DurableOfflineEngine:
    def __init__(self, path: str | Path, initial_equity: float):
        self.path=Path(path)
        self.risk=AccountRisk(initial_equity)
        self.engine=OfflineExecution()
        self._opened=False
        self._reopened=False
        self._armed_once=False

    def _lock_path(self):
        return self.path.with_name(self.path.name+".lock")

    def _write_under_lock(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data=checkpoint(self.engine,self.risk).encode("utf-8")
        fd,name=tempfile.mkstemp(prefix=".work15-p2-",dir=self.path.parent)
        try:
            os.fchmod(fd,0o600)
            with os.fdopen(fd,"wb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            os.replace(name,self.path)
            dfd=os.open(self.path.parent,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(dfd)
            finally:os.close(dfd)
        finally:
            if os.path.exists(name):os.unlink(name)

    def _guarded(self, action: Callable[[],object]):
        if not self._opened:raise SimulationBlocked("ENGINE_NOT_OPEN")
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with open(self._lock_path(),"a+b") as lock:
            os.fchmod(lock.fileno(),0o600)
            fcntl.flock(lock,fcntl.LOCK_EX)
            try:
                if self.path.exists():
                    disk=self.path.read_text(encoding="utf-8")
                    current=checkpoint(self.engine,self.risk)
                    if disk!=current:
                        self.engine.kill=True
                        raise SimulationBlocked("CONCURRENT_OR_EXTERNAL_CHECKPOINT_CHANGE")
                try:
                    result=action()
                except BaseException:
                    self.engine.kill=True
                    self._write_under_lock()
                    raise
                self._write_under_lock()
                return result
            finally:fcntl.flock(lock,fcntl.LOCK_UN)

    def open(self):
        if self._opened:raise SimulationBlocked("ENGINE_ALREADY_OPEN")
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with open(self._lock_path(),"a+b") as lock:
            os.fchmod(lock.fileno(),0o600)
            fcntl.flock(lock,fcntl.LOCK_EX)
            try:
                if self.path.exists():
                    self._reopened=True
                    snapshot=self.path.read_text(encoding="utf-8")
                    self.engine=restore(snapshot)
                    self.risk=restore_risk(snapshot,self.risk.initial_equity)
                else:
                    self.engine=OfflineExecution()
                    self.engine.kill=True  # even fresh process must be explicitly initialized by operator
                self._write_under_lock()
                self._opened=True
            finally:fcntl.flock(lock,fcntl.LOCK_UN)
        return {"status":"OFFLINE_OPENED_KILL_LATCHED","execution_permitted":False}

    def start_new_simulation(self):
        """Only on a fresh checkpoint; never reset an existing hard stop."""
        def action():
            if self.engine.kill is False:
                raise SimulationBlocked("SIMULATION_ALREADY_ARMED")
            if self.engine.orders or self.engine.fill_ids or self.engine.positions:
                raise SimulationBlocked("CANNOT_RESET_EXISTING_TRADE_STATE")
            if self.risk.hard_latched or self.risk.soft_latched:
                raise SimulationBlocked("RISK_LATCHED")
            # Opening an existing checkpoint is intentionally not a way to rearm.
            if self._reopened or self._armed_once:
                raise SimulationBlocked("RESTART_RECONCILIATION_REQUIRED")
            self.engine.kill=False
            self._armed_once=True
            return {"status":"OFFLINE_SIMULATION_ONLY","execution_permitted":False}
        return self._guarded(action)

    def submit(self,client_id,contract,side,quantity,equity):
        def action():
            if not risk_admission(self.risk,equity)["offline_new_order_allowed"]:
                self.engine.kill=True
                raise SimulationBlocked("ACCOUNT_RISK_GATE_BLOCKED")
            return self.engine.submit(client_id,contract,side,quantity)
        return self._guarded(action)

    def acknowledge(self,client_id):
        return self._guarded(lambda:self.engine.acknowledge(client_id))

    def fill(self,client_id,fill_id,quantity):
        return self._guarded(lambda:self.engine.fill(client_id,fill_id,quantity))

    def cancel(self,client_id):
        return self._guarded(lambda:self.engine.cancel(client_id))

    def cancel_ack(self,client_id):
        return self._guarded(lambda:self.engine.cancel_ack(client_id))

    def connection_lost(self):
        return self._guarded(lambda:self.engine.reconnect())

    def kill_switch(self):
        return self._guarded(lambda:self.engine.emergency_stop())

    def status(self):
        return {"opened":self._opened,"kill":self.engine.kill,
                "pending_reconciliation":sum(o.state=="RECONCILIATION_REQUIRED" for o in self.engine.orders.values()),
                "simulated_order_count":len(self.engine.orders),
                "risk_state":self.risk.state,
                "external_order_calls":0,"execution_permitted":False}
