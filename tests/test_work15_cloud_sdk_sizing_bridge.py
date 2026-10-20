"""No-network contract tests for Work15 cloud preparation SDK sizing bridge."""
import pytest
from services.trading.bplus.work15.cloud_order_loop import Work15CloudOrderLoop, TradingLoopBlocked
from services.trading.bplus.work15.sdk_broker_runtime import SDKBrokerRuntime
from services.trading.bplus.work15.dynamic_sizing import SizingBlocked

def test_verified_sdk_sizing_passes_to_existing_preparation(monkeypatch):
    loop=Work15CloudOrderLoop.__new__(Work15CloudOrderLoop)
    loop.expected_contract="MNQZ26"
    runtime=SDKBrokerRuntime.__new__(SDKBrokerRuntime)
    runtime.contract="MNQZ26"
    proof={"source":"LS_DEMO_CONTRACT_INITIAL_MARGIN"}
    limits=object()
    captured={}
    monkeypatch.setattr(loop,"_assert_active",lambda generation: captured.update(generation=generation))
    monkeypatch.setattr(runtime,"sizing_facts_with_margin_evidence",
                        lambda *,margin_evidence: captured.setdefault("proof",margin_evidence) or "facts")
    def prepare(inference,*,generation,sizing_facts,risk_limits):
        captured.update(facts=sizing_facts,limits=risk_limits,inference=inference)
        return "candidate"
    monkeypatch.setattr(loop,"prepare_sized",prepare)
    assert loop.prepare_from_sdk_runtime({"signal":"test"},generation=1,
        broker_runtime=runtime,margin_evidence=proof,risk_limits=limits)=="candidate"
    assert captured["proof"] is proof and captured["limits"] is limits

def test_unverified_margin_blocks_preparation(monkeypatch):
    loop=Work15CloudOrderLoop.__new__(Work15CloudOrderLoop)
    loop.expected_contract="MNQZ26"
    runtime=SDKBrokerRuntime.__new__(SDKBrokerRuntime)
    runtime.contract="MNQZ26"
    monkeypatch.setattr(loop,"_assert_active",lambda generation:None)
    def denied(*,margin_evidence):
        raise SizingBlocked("MARGIN_ATTESTATION_REQUIRED")
    monkeypatch.setattr(runtime,"sizing_facts_with_margin_evidence",denied)
    with pytest.raises(TradingLoopBlocked,match="BROKER_SIZING_EVIDENCE_BLOCKED"):
        loop.prepare_from_sdk_runtime({},generation=1,broker_runtime=runtime,
            margin_evidence={},risk_limits=object())
