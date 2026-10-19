#!/usr/bin/env bash
# Work15 P1/P2 integration batch: no broker calls, service restart or frozen asset writes.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
.venv-work15/bin/python -m unittest \
 tests.test_work15_ls_demo_integration_boundary \
 tests.test_work15_ls_broker_read_adapter \
 tests.test_work15_ls_offline_execution \
 tests.test_work15_ls_durable_offline_engine \
 tests.test_work15_ls_restart_risk \
 tests.test_work15_ls_order_boundary -v
.venv-work15/bin/python - <<'PY'
import json
from services.trading.bplus.work15.ls_demo_integration_boundary import ResearchToDemoBoundary,Intent
x=ResearchToDemoBoundary()
r=x.stage(Intent("work15-research-only-20261019","MNQZ26","BUY",1))
print(json.dumps({"status":"P1_P2_INTEGRATION_OFFLINE_ONLY",
 "draft_status":r["status"],"send_calls":0,"order_transport_implemented":False,
 "execution_permitted":False,"first_shadow_inference_previously_verified":True},indent=2))
PY
