from scripts.work15_pg_dynamic_contract_audit import audit

def test_current_pg_dynamic_wiring_is_not_misreported_ready():
    result=audit()
    assert result["cloud_dynamic_sizing_present"] is True
    assert "MULTI_CONTRACT_FILL_EXIT_RECONCILIATION_REQUIRED" in result["blockers"]
    assert not {"pg_signal_guard","pg_claim_guard","broker_sdk_order",
                "broker_risk_pin","broker_claim_response"} & set(result["blockers"])
    assert result["status"]=="PG_DYNAMIC_MULTI_CONTRACT_NOT_READY"
    assert result["programgarden_saved_workflow_inspected"] is False
    assert result["orders_sent"]==0
    assert result["execution_permitted"] is False
