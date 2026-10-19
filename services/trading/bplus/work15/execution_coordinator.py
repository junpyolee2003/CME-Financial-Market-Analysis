"""Single-owner DEMO runtime boundary and explicit readiness verdict.

Does not generate operating proof from observations. Broker-specific evidence
provider and protective manager must be installed in the SAME Cloud owner.
Absent provider or unverified exit capability means NO orders, including when
the PG lease is alive. No network or SDK session is created here.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, Awaitable
from .cloud_order_loop import Work15CloudOrderLoop, BrokerExecutionInputs, TradingLoopBlocked
from .protective_supervision import BrokerProtectionSnapshot, protective_disposition

@dataclass(frozen=True)
class RuntimeAdapters:
    broker_evidence_provider: Callable[..., Awaitable[BrokerExecutionInputs]] | None = None
    protective_manager: Callable[..., Awaitable[BrokerProtectionSnapshot]] | None = None

class CloudExecutionCoordinator:
    def __init__(self, loop: Work15CloudOrderLoop, adapters: RuntimeAdapters | None = None):
        self.loop=loop
        self.adapters=adapters or RuntimeAdapters()
        self.last_verdict="DORMANT"

    def readiness(self):
        state=self.loop.status()
        reasons=[]
        if not state["control"]["workflow_active"]: reasons.append("PG_LEASE_NOT_ACTIVE")
        if state["broker_journal_kill"]: reasons.append("BROKER_JOURNAL_KILLED")
        if state["unknown_broker_commands"]: reasons.append("UNKNOWN_COMMAND_RECONCILIATION")
        if not callable(self.adapters.broker_evidence_provider): reasons.append("BROKER_EVIDENCE_PROVIDER_MISSING")
        if not callable(self.adapters.protective_manager): reasons.append("PROTECTIVE_MANAGER_MISSING")
        return {"status":"BLOCKED" if reasons else "READY_FOR_INDEPENDENT_BROKER_ATTESTATION",
                "blockers":reasons,"actual_order_success_attested":False}

    async def step(self, inference, *, generation:int):
        self.loop._assert_active(generation)
        candidate=self.loop.prepare(inference,generation=generation)
        if candidate is None:
            self.last_verdict="HOLD"
            return {"status":"HOLD","transport_attempted":False}
        readiness=self.readiness()
        if readiness["blockers"]:
            self.last_verdict="BLOCKED_RUNTIME_READINESS"
            raise TradingLoopBlocked(",".join(readiness["blockers"]))
        # The protective manager supplies broker-grounded state first. It must
        # continue operating independently of the PG entry lease.
        snapshot=await self.adapters.protective_manager(contract=candidate.contract)
        if not isinstance(snapshot,BrokerProtectionSnapshot):
            raise TradingLoopBlocked("PROTECTIVE_SNAPSHOT_INVALID")
        protection=protective_disposition(control_active=True,evidence=snapshot)
        if not protection["confirmed_flat"]:
            raise TradingLoopBlocked("EXISTING_EXPOSURE_OR_UNVERIFIED_BROKER_STATE")
        self.loop._assert_active(generation)
        evidence=await self.adapters.broker_evidence_provider(candidate=candidate,snapshot=snapshot)
        if not isinstance(evidence,BrokerExecutionInputs):
            raise TradingLoopBlocked("BROKER_EVIDENCE_INVALID")
        # Never allow the evidence provider to substitute a less stringent
        # protection snapshot than the one fetched from the protective manager.
        if evidence.protective_snapshot!=snapshot:
            raise TradingLoopBlocked("BROKER_PROTECTION_EVIDENCE_MISMATCH")
        self.loop._assert_active(generation)
        self.last_verdict="BROKER_ADAPTER_DISPATCH_REQUESTED"
        return await self.loop.execute(candidate,generation=generation,evidence=evidence)
