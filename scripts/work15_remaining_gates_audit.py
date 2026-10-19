"""Work15 fixed-scope gate 4/5/6 read-only deployment readiness.

No HTTP, provider fetch, signals, model predict, systemd changes, or archive writes.
Does not promote date-only ALFRED vintages or Fed RSS to historical PIT.
"""
from __future__ import annotations
import argparse,json,subprocess
from pathlib import Path
from datetime import datetime,timezone

SERVICES=("work15-research-shadow.service","work15-shadow-receiver.service","work15-ai.service")
REPORT="data/runtime/competition2026/work15_research_shadow.json"
SNAPSHOT="data/runtime/competition2026/work15_multisource/snapshot-41wws_0m"

def check(root=".",*,service_check=None):
    root=Path(root).resolve()
    if service_check is None:
        def service_check(name):
            r=subprocess.run(["systemctl","is-active",name],capture_output=True,text=True,timeout=8)
            return r.stdout.strip() if r.returncode==0 else "inactive_or_unavailable"
    services={s:service_check(s) for s in SERVICES}
    report_path=root/REPORT
    shadow={}
    if report_path.is_file():
        try:
            r=json.loads(report_path.read_text(encoding="utf-8"))
            shadow={"status":r.get("status"),"observed_at_utc":r.get("observed_at_utc"),
                    "m15_warmup":r.get("m15_warmup",{}),
                    "model_inference_executed":bool(r.get("model_inference_executed")),
                    "execution_permitted":r.get("execution_permitted"),
                    "production_ready":r.get("production_ready")}
        except (OSError,ValueError,TypeError):shadow={"status":"INVALID_SHADOW_REPORT"}
    else:shadow={"status":"MISSING_SHADOW_REPORT"}
    # Existing source shows a token-protected loopback route, but we do not
    # infer that the active systemd unit serves it or is reachable from ProgramGarden.
    shadow_script=root/"scripts/work15_research_shadow.py"
    source=shadow_script.read_text(encoding="utf-8") if shadow_script.is_file() else ""
    route_implemented=all(x in source for x in (
        '"/v1/research/summary"','WORK15_RESEARCH_READ_TOKEN','"127.0.0.1",8771'))
    vm_services_up=all(v=="active" for v in services.values())
    status="GATE6_SERVICES_ACTIVE_ROUTE_UNVERIFIED" if vm_services_up else "GATE6_SERVICE_HEALTH_INCOMPLETE"
    return {"status":status,"gate4":{"status":"BLOCKED_EXTERNAL_PIT_ATTESTATION",
              "historic_macro_original_intraday_receipt_verified":False,
              "historic_fj_webull_news_equivalence_verified":False,
              "broker_clock_and_roll_verified":False},
            "gate5":{"status":"BLOCKED_MULTISOURCE_INFERENCE",
              "can_evaluate_existing_price_only_shadow":True,
              "multi_source_model_feature_equivalence_verified":False,
              "multi_source_model_inference_executed":False,
              "no_model_refit":True},
            "gate6":{"status":"PARTIAL_OPERATIONS_AUDIT",
              "services":services,"services_all_active":vm_services_up,
              "shadow":shadow,
              "authenticated_loopback_route_implemented_in_code":route_implemented,
              "authenticated_loopback_route_live_verified":False,
              "programgarden_connection_verified":False},
            "completed_gate_count":3,"total_gate_count":6,
            "execution_permitted":False,"production_ready":False,
            "no_broker_or_provider_calls":True}

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--root",default=".")
    args=a.parse_args()
    print(json.dumps(check(args.root),indent=2,ensure_ascii=False))
if __name__=="__main__":main()
