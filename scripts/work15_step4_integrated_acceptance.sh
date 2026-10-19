#!/usr/bin/env bash
# FINAL one-shot Work15 Step4 integrated acceptance.
# Read-only runtime inspections; NO LS order/account requests and NO restarts.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${WORK15_PYTHON:-.venv-work15/bin/python}"
EXPECTED="work15-programgarden-model-inference-20261018"
echo "==== WORK15 STEP4 FINAL BATCH ===="
echo "BRANCH=$(git branch --show-current) HEAD=$(git rev-parse --short HEAD)"
if [ "$(git branch --show-current)" != "$EXPECTED" ]; then echo "BLOCKED_WRONG_BRANCH"; exit 2; fi
echo "SECTION 1: SOURCE COMPILE AND ALL RELEVANT UNIT SUITES"
"$PY" -m compileall -q services/trading/bplus/work15
"$PY" -m unittest -v \
 tests.test_work15_pg_control_lease \
 tests.test_work15_research_order_bridge \
 tests.test_work15_tc_position_projection \
 tests.test_work15_cloud_order_loop \
 tests.test_work15_protective_supervision \
 tests.test_work15_runtime_pipeline_wiring \
 tests.test_work15_execution_coordinator \
 tests.test_work15_protective_executor
echo "SECTION 2: SINGLE CLOUD SERVICE SNAPSHOT"
for unit in work15-ai.service work15-shadow-receiver.service work15-research-shadow.service work15-research-readonly.service; do
 printf '%s: %s / %s\n' "$unit" "$(systemctl is-active "$unit" 2>/dev/null || true)" "$(systemctl is-enabled "$unit" 2>/dev/null || true)"
done
echo "SECTION 3: LOCAL WORK15 SERVER REACHABILITY (no secrets)"
"$PY" - <<'PY'
import json, urllib.request,urllib.error
from pathlib import Path
import ast
code=ast.parse(Path('services/trading/bplus/work15/service.py').read_text())
txt=Path('services/trading/bplus/work15/service.py').read_text()
for p in ('/v1/control/start','/v1/control/heartbeat','/v1/control/stop','/v1/control/status'):
 assert p in txt
print('CODE_CONTROL_ROUTES=4_PRESENT')
for port in (8765,8000):
 try:
  with urllib.request.urlopen(f'http://127.0.0.1:{port}/v1/control/status',timeout=3) as response:
   print('HTTP_PORT',port,'STATUS',response.status)
 except urllib.error.HTTPError as ex:
  print('HTTP_PORT',port,'STATUS',ex.code,'AUTH_REQUIRED' if ex.code==401 else 'NOT_CONFIRMED')
 except Exception as ex:
  print('HTTP_PORT',port,'TRANSPORT',type(ex).__name__)
PY
echo "SECTION 4: ORDER TRANSMISSION / OPERATIONAL RELEASE AUDIT"
"$PY" - <<'PY'
from pathlib import Path
source=Path('services/trading/bplus/work15/service.py').read_text()
assert 'execution_permitted=False' in source
assert 'operational_side=\'HOLD\'' in source
loop=Path('services/trading/bplus/work15/cloud_order_loop.py').read_text()
assert 'submit_candidate(' in loop
assert 'self._assert_active(generation)' in loop
print('RESEARCH_API_FAIL_CLOSED=YES')
print('ORDER_LOOP_MODULE_PRESENT=YES')
print('ORDER_LOOP_IN_RUNNING_SERVICE=NOT_ATTESTED')
print('BROKER_ACCOUNT_POSITION_EVIDENCE=NOT_ATTESTED')
print('PROTECTIVE_EXIT_EXECUTOR=NOT_ATTESTED')
print('LS_DEMO_ORDER_FILL_EXIT=NOT_TESTED')
PY
echo "SECTION 5: OPTIONAL ONE-TIME WORK15-AI DEPLOYMENT"
if [ "${WORK15_APPLY_AI_RESTART:-0}" = 1 ]; then
  sudo -n systemctl restart work15-ai.service
  sleep 3
  systemctl is-active --quiet work15-ai.service || { echo "BLOCKED_AI_RESTART"; exit 7; }
  echo "WORK15_AI_RESTARTED_ONCE"
else
  echo "DEPLOYMENT_NOT_REQUESTED"
fi
echo "SECTION 6: RUNTIME DEPENDENCY VERDICT"
"$PY" - <<'PY'
from pathlib import Path
src=Path("services/trading/bplus/work15/service.py").read_text()
receiver=Path("scripts/work15_shadow_receiver.py").read_text()
assert "candidate_from_inference(r,expected_contract=contract)" in src
assert "NO_ACCEPTED_PRODUCTION_MNQ_BARS" in src
assert "ACCEPTED_MNQ_BARS_STALE" in src
assert "BROKER_EVIDENCE_PROVIDER_NOT_CONNECTED" in src
assert "PROTECTIVE_EXIT_EXECUTOR_NOT_CONNECTED" in src
assert "Do not POST /v1/observations" in receiver
print("RESEARCH_TO_CANDIDATE_RUNTIME_SOURCE=CONNECTED")
print("CERTIFIED_MARKET_DATA_PUBLISHER=NOT_CONNECTED")
print("BROKER_EVIDENCE_PROVIDER=NOT_CONNECTED")
print("AUTOMATED_PROTECTIVE_EXIT=NOT_CONNECTED")
print("REAL_DEMO_ORDER_FILL_EXIT=NOT_VERIFIED")
print("FINAL_OPERATIONAL_TRADING_STATUS=BLOCKED")
PY
echo "NO_LS_ORDER_OR_OAUTH_CALLS"
echo "WORK15_STEP4_FINAL_BATCH_COMPLETED"
