#!/usr/bin/env bash
# Final one-shot research-only closeout. No network, no order, no service restart.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
PY=.venv-work15/bin/python
"$PY" -m unittest \
 tests.test_work15_ls_order_boundary \
 tests.test_work15_broker_readiness_audit \
 tests.test_work15_account_readonly_probe \
 tests.test_work15_ls_account_schema_inventory \
 tests.test_work15_remaining_gates_audit -v
"$PY" -m scripts.work15_broker_readiness_audit
"$PY" - <<'PY'
import json
from pathlib import Path
from services.trading.bplus.work15.ls_order_boundary import evaluate
r=evaluate({"source":"FROZEN_WORK14_PRICE_SHADOW","execution_permitted":False,
            "contract":"MNQZ26","side":"HOLD","signal_id":"research-disabled-gate"})
report=Path("data/runtime/competition2026/work15_research_shadow.json")
if report.is_file():
    raw=json.loads(report.read_text())
    print(json.dumps({"final_gate":"NOT_APPROVED_FOR_ORDERS",
       "shadow_status":raw.get("status"),
       "shadow_last_observed_utc":raw.get("observed_at_utc"),
       "shadow_inference_executed":raw.get("model_inference_executed"),
       "warmup":raw.get("m15_warmup"),
       "ls_order_boundary":r,"orders_sent":0},ensure_ascii=False,indent=2))
else:
    print(json.dumps({"final_gate":"BLOCKED_NO_SHADOW_REPORT",
        "ls_order_boundary":r,"orders_sent":0},ensure_ascii=False,indent=2))
PY
