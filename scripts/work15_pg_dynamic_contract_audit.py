"""Offline source-of-truth audit of ProgramGarden dynamic-size migration.

Does not access ProgramGarden, the broker, credentials or runtime services.
Avoids claiming that an exported graph represents the saved app workflow.
"""
from pathlib import Path
import json
ROOT=Path(__file__).resolve().parents[1]
TARGETS={
 "pg_signal_guard":("scripts/work15_programgarden_operations_patch.py",'r["quantity"]!=1'),
 "pg_claim_guard":("scripts/work15_programgarden_operations_patch.py",'r["order"]["quantity"]!=1'),
 "broker_sdk_order":("services/trading/bplus/work15/paper_execution.py","CndiOrdPrc=0.,OrdQty=1"),
 "broker_risk_pin":("services/trading/bplus/work15/paper_execution.py","side=candidate.side,quantity=1,"),
 "broker_claim_response":("services/trading/bplus/work15/paper_execution.py","exchange=\'CME\',quantity=1,price="),
}
def audit(root=ROOT):
    pinned={}
    for key,(path,needle) in TARGETS.items():
        source=(Path(root)/path).read_text(encoding="utf-8")
        pinned[key]={"file":path,"single_contract_literal_present":needle in source}
    dynamic=(Path(root)/"services/trading/bplus/work15/cloud_order_loop.py").read_text(encoding="utf-8")
    canonical=(Path(root)/"services/trading/bplus/work15/canonical_trading_policy.py").read_text(encoding="utf-8")
    support=("prepare_from_sdk_runtime" in dynamic
             and "sized_candidate_facts" in dynamic
             and "calculate_mnq_quantity" in canonical)
    blockers=[key for key,item in pinned.items() if item["single_contract_literal_present"]]
    if not support: blockers.append("CLOUD_DYNAMIC_SIZING_NOT_FOUND")
    protection=(Path(root)/"services/trading/bplus/work15/fill_protection.py").read_text(encoding="utf-8")
    if "q!=1" in protection or "POSITION_SCOPE_OR_QUANTITY_REQUIRES_MANUAL_RECONCILIATION" in protection:
        blockers.append("MULTI_CONTRACT_FILL_EXIT_RECONCILIATION_REQUIRED")
    return {"status":"PG_DYNAMIC_MULTI_CONTRACT_NOT_READY" if blockers else "SOURCE_ONLY_NO_APP_ATTESTATION",
        "blockers":blockers,"details":pinned,
        "cloud_dynamic_sizing_present":support,
        "programgarden_saved_workflow_inspected":False,
        "mnq_margin_provider_attested":False,
        "orders_sent":0,"execution_permitted":False}
if __name__=="__main__":
    print(json.dumps(audit(),ensure_ascii=False,indent=2))
