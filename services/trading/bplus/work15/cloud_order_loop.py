"""Work15 step 4: one Cloud-side order orchestration boundary.

ProgramGarden does not own or transmit broker orders. The Cloud caller supplies
fresh server inference and broker-attested inputs. The sole SDK transmission
entry point is research_order_bridge.submit_candidate. No risk evidence,
quotes, broker enum values, or operator authorization are manufactured here.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

from .dynamic_sizing import BrokerSizingFacts, StrategyRiskLimits, SizingBlocked
from .canonical_trading_policy import sized_candidate_facts
from .pg_control_lease import ProgramGardenControl
from .research_order_bridge import (
    OrderCandidate, ResearchSignalBlocked, candidate_from_inference, submit_candidate,
)
from .ls_demo_sdk_adapter import LSDEMOAdapter
from .ls_live_admission import LiveAdmission
from .protective_supervision import BrokerProtectionSnapshot, protective_disposition


class TradingLoopBlocked(PermissionError):
    pass


@dataclass(frozen=True)
class BrokerExecutionInputs:
    """Evidence is created by an authorized broker adapter, never from AI output."""
    sdk_order_block: Any
    side_codes: Mapping[str, str]
    admission: LiveAdmission
    protective_snapshot: BrokerProtectionSnapshot | None = None
    sizing_facts: BrokerSizingFacts | None = None
    risk_limits: StrategyRiskLimits | None = None


class Work15CloudOrderLoop:
    """Integrates steps 1-3 but remains dormant until evidence is supplied."""

    def __init__(self, *, control: ProgramGardenControl, adapter: LSDEMOAdapter,
                 expected_contract: str):
        if not isinstance(control, ProgramGardenControl):
            raise TypeError("CONTROL_REQUIRED")
        if not isinstance(adapter, LSDEMOAdapter):
            raise TypeError("LS_ADAPTER_REQUIRED")
        self.control = control
        self.adapter = adapter
        self.expected_contract = expected_contract

    def _assert_active(self, generation: int):
        if type(generation) is not int or generation < 1:
            raise TradingLoopBlocked("CONTROL_GENERATION_INVALID")
        state = self.control.status()
        if not state["workflow_active"] or state["generation"] != generation:
            raise TradingLoopBlocked("PG_CONTROL_STOPPED_EXPIRED_OR_STALE")

    def prepare(self, inference: Mapping[str, Any], *, generation: int) -> OrderCandidate | None:
        """No market-data access or broker orders; returns one provenance-bound candidate."""
        self._assert_active(generation)
        candidate = candidate_from_inference(inference, expected_contract=self.expected_contract)
        self._assert_active(generation)
        return candidate

    def prepare_sized(self, inference: Mapping[str, Any], *, generation: int,
                      sizing_facts: BrokerSizingFacts, risk_limits: StrategyRiskLimits) -> OrderCandidate | None:
        """Prepare quantity-specific research candidate from broker-attested facts."""
        candidate=self.prepare(inference,generation=generation)
        if candidate is None:
            return None
        # The sized candidate must use the very same stop risk as the
        # operator-approved policy, not merely pass this check at dispatch.
        if not isinstance(risk_limits, StrategyRiskLimits):
            raise TradingLoopBlocked('DYNAMIC_RISK_POLICY_REQUIRED')
        try:
            signal_stop=Decimal(str(candidate.stop_points))
            approved_stop=Decimal(str(risk_limits.stop_distance_points))
        except (ValueError, InvalidOperation, TypeError):
            raise TradingLoopBlocked('CANDIDATE_STOP_DISTANCE_INVALID') from None
        if (not signal_stop.is_finite() or signal_stop<=0 or
                signal_stop!=approved_stop):
            raise TradingLoopBlocked('CANDIDATE_STOP_RISK_POLICY_MISMATCH')
        try:
            qty=sized_candidate_facts(sizing_facts,risk_limits)['quantity']
        except SizingBlocked as exc:
            raise TradingLoopBlocked('DYNAMIC_SIZING_BLOCKED') from exc
        if qty<1:
            return None
        key=hashlib.sha256(json.dumps(['WORK15_SIZED_ORDER_V1',candidate.command_id,qty],
            separators=(',',':')).encode()).hexdigest()
        return replace(candidate,quantity=qty,command_id=key)

    def prepare_from_sdk_runtime(self, inference: Mapping[str, Any], *,
                                 generation: int, broker_runtime,
                                 margin_evidence: Mapping[str, Any],
                                 risk_limits: StrategyRiskLimits) -> OrderCandidate | None:
        """Reuse the single private LS SDK account owner for sized candidates.

        Does not fetch margin, authorize a broker order, or transmit.
        The caller must provide genuinely broker-attested contract margin.
        """
        from .sdk_broker_runtime import SDKBrokerRuntime
        if not isinstance(broker_runtime, SDKBrokerRuntime):
            raise TradingLoopBlocked("LS_SDK_RUNTIME_REQUIRED")
        if broker_runtime.contract != self.expected_contract:
            raise TradingLoopBlocked("BROKER_CONTRACT_MISMATCH")
        self._assert_active(generation)
        try:
            facts=broker_runtime.sizing_facts_with_margin_evidence(
                margin_evidence=margin_evidence)
        except SizingBlocked as exc:
            raise TradingLoopBlocked("BROKER_SIZING_EVIDENCE_BLOCKED") from exc
        return self.prepare_sized(
            inference,generation=generation,sizing_facts=facts,
            risk_limits=risk_limits)

    async def execute(self, candidate: OrderCandidate, *, generation: int,
                      evidence: BrokerExecutionInputs):
        """Stop is checked immediately before the SDK boundary.

        An in-flight broker request cannot be revoked by a concurrent stop;
        on uncertain acknowledgement the durable broker journal and recovery
        logic remain authoritative. Protective exits must be managed separately.
        """
        self._assert_active(generation)
        if not isinstance(candidate, OrderCandidate):
            raise TradingLoopBlocked("CANDIDATE_REQUIRED")
        if not isinstance(evidence, BrokerExecutionInputs):
            raise TradingLoopBlocked("BROKER_EVIDENCE_REQUIRED")
        if not isinstance(evidence.admission, LiveAdmission) or evidence.admission.scope != "LS_PAPER_ONLY":
            raise TradingLoopBlocked("PAPER_OPERATOR_RELEASE_REQUIRED")
        if evidence.admission.expected_contract != self.expected_contract:
            raise TradingLoopBlocked("BROKER_CONTRACT_MISMATCH")
        # NEW entries must not fire with any unverified or existing exposure.
        if evidence.protective_snapshot is None:
            raise TradingLoopBlocked("BROKER_PROTECTION_SNAPSHOT_REQUIRED")
        supervision = protective_disposition(control_active=True, evidence=evidence.protective_snapshot)
        if not supervision["confirmed_flat"]:
            raise TradingLoopBlocked("FLAT_POSITION_AND_ORDERS_NOT_ATTESTED")
        if self.adapter.journal.state()["kill"] is not False or self.adapter.journal.state()["unknown_count"]:
            raise TradingLoopBlocked("BROKER_COMMAND_JOURNAL_BLOCKED")
        if evidence.sizing_facts is None or evidence.risk_limits is None:
            raise TradingLoopBlocked("DYNAMIC_SIZING_EVIDENCE_REQUIRED")
        try:
            sizing=sized_candidate_facts(evidence.sizing_facts,evidence.risk_limits)
        except SizingBlocked as exc:
            raise TradingLoopBlocked("DYNAMIC_SIZING_BLOCKED") from exc
        # The calculated risk budget is valid only for the stop distance used
        # to size the order. Reject a changed stop rather than retaining a
        # larger quantity under weaker protection.
        if candidate.contract != self.expected_contract:
            raise TradingLoopBlocked("CANDIDATE_CONTRACT_MISMATCH")
        try:
            candidate_stop=Decimal(str(candidate.stop_points))
            policy_stop=Decimal(str(evidence.risk_limits.stop_distance_points))
        except (ValueError, InvalidOperation, TypeError):
            raise TradingLoopBlocked("CANDIDATE_STOP_DISTANCE_INVALID") from None
        if not candidate_stop.is_finite() or candidate_stop <= 0 or candidate_stop != policy_stop:
            raise TradingLoopBlocked("CANDIDATE_STOP_RISK_POLICY_MISMATCH")
        if type(candidate.quantity) is not int or candidate.quantity<1 or candidate.quantity!=sizing['quantity']:
            raise TradingLoopBlocked("CANDIDATE_QUANTITY_NOT_CURRENTLY_APPROVED")
        self._assert_active(generation)
        return await submit_candidate(
            candidate,
            sdk_block=evidence.sdk_order_block,
            attested_side_codes=evidence.side_codes,
            adapter=self.adapter,
            admission=evidence.admission,
        )

    def status(self):
        c = self.control.status()
        j = self.adapter.journal.state()
        return dict(
            control=c,
            broker_journal_kill=j["kill"],
            unknown_broker_commands=j["unknown_count"],
            automatic_broker_admission=False,
            stage4_runtime_wiring="REQUIRES_BROKER_EVIDENCE_PROVIDER_AND_PROTECTIVE_MANAGER",
        )
