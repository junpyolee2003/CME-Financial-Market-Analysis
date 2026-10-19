"""Read-only Work15 broker activation gap report. No order/account API requests."""
from __future__ import annotations
import json
from pathlib import Path
import argparse
import re
import subprocess
from datetime import datetime,timezone
TRS={"new":"CIDBT00100","amend":"CIDBT00900","cancel":"CIDBT01000","order_history":"CIDBQ01800","order_fill_detail":"CIDBQ02400","positions":"CIDBQ01500","cash_balance":"CIDBQ03000","master":"o3101","accept_event":"TC1","reply_event":"TC2","fill_event":"TC3"}
SERVICES=("work15-research-shadow.service","work15-shadow-receiver.service","work15-ai.service","work15-research-readonly.service")
def audit(root:Path,check_service=None):
    root=root.resolve()
    if check_service is None:
        def check_service(name):
            p=subprocess.run(("systemctl","is-active",name),capture_output=True,text=True,timeout=6)
            return p.stdout.strip() if p.returncode==0 else "inactive_or_unknown"
    files={
      "research_service":root/"services/trading/bplus/work15/service.py",
      "fake_broker":root/"services/trading/bplus/broker.py",
      "fake_work15_broker":root/"services/trading/bplus/work15/fake_broker.py",
      "risk_policy":root/"services/trading/bplus/policy.py",
      "risk_account":root/"services/trading/bplus/risk.py",
      "clock_hypothesis":root/"services/trading/bplus/evidence/clock_alignment.py",
      "master_probe":root/"services/trading/ls_mnq_probe.py",
      "readonly_workflow":root/"services/trading/bplus/work15/workflow.py"
    }
    source={}
    for name,p in files.items():
        if p.is_file():
            source[name]=p.read_text(encoding="utf-8")
    service=source.get("research_service","")
    mock=source.get("fake_work15_broker","")
    safeguards={
      "research_service_has_no_order_endpoints":bool(service) and "@app.post('/v1/order'" not in service and "@app.post('/v1/orders'" not in service,
      "research_service_forces_execution_false":bool(service) and "execution_permitted=False" in service and "operational_quantity=0" in service,
      "work15_fake_broker_no_external_transport":bool(mock) and "no HTTP client" in mock,
      "risk_code_present":"risk_policy" in source and "risk_account" in source,
      "clock_module_explicitly_unattested":"clock_hypothesis" in source and "never an LS clock attestation" in source["clock_hypothesis"],
      "master_readonly_probe_present":"master_probe" in source
    }
    report_path=root/"data/runtime/competition2026/work15_research_shadow.json"
    report={}
    if report_path.is_file():
        try:
            r=json.loads(report_path.read_text(encoding="utf-8"))
            warm=r.get("m15_warmup",{})
            report={"status":r.get("status"),"observed_at_utc":r.get("observed_at_utc"),
                    "model_inference_executed":r.get("model_inference_executed"),
                    "m15_warmup":warm,"execution_permitted":r.get("execution_permitted")}
        except (ValueError,OSError,TypeError):report={"status":"INVALID"}
    return {"status":"OFFLINE_BROKER_READINESS_AUDIT_RESEARCH_ONLY",
      "asof_utc":datetime.now(timezone.utc).isoformat(),
      "services":{x:check_service(x) for x in SERVICES},
      "component_presence":{k:k in source for k in files},
      "static_guards":safeguards,
      "shadow_latest":report,
      "official_overseas_futures_tr_catalog":TRS,
      "external_order_api_requests_made":0,
      "broker_account_permission_verified":False,
      "simulation_order_entitlement_verified":False,
      "broker_authoritative_positions_and_outstanding_orders_verified":False,
      "actual_mnq_active_contract_and_roll_verified":False,
      "broker_clock_verified":False,
      "order_transport_end_to_end_verified":False,
      "orders_submitted":0,"execution_permitted":False,"production_ready":False,
      "blockers":[
        "BROKER_DEMO_TR_ENTITLEMENT_NOT_ATTESTED",
        "ACTUAL_CONTRACT_AND_PROVIDER_CLOCK_NOT_ATTESTED",
        "ACCOUNT_ORDER_FILL_AND_POSITION_RECONCILIATION_MISSING",
        "CIDBT_ORDER_TRANSPORT_NOT_IMPLEMENTED_OR_TESTED_IN_WORK15",
        "SHADOW_PRICE_INFERENCE_UNVERIFIED_UNTIL_WARMUP",
        "MULTISOURCE_PIT_AND_MODEL_INPUT_COMPATIBILITY_UNVERIFIED"
      ]}
def main():
    p=argparse.ArgumentParser();p.add_argument("--root",default=".")
    a=p.parse_args()
    print(json.dumps(audit(Path(a.root)),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
