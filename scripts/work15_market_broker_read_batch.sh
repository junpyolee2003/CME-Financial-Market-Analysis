#!/usr/bin/env bash
# Single batch: activate read-only matched market evidence + one broker response collection.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${WORK15_PYTHON:-.venv-work15/bin/python}"
test "$(git branch --show-current)" = work15-programgarden-model-inference-20261018
echo "=== WORK15 MARKET + BROKER READ CONNECTORS ==="
echo "HEAD=$(git rev-parse --short HEAD)"
"$PY" -m compileall -q services/trading/bplus/work15 scripts/work15_shadow_receiver.py scripts/work15_broker_response_bridge.py
"$PY" -m unittest -v tests.test_work15_market_evidence_bridge tests.test_work15_runtime_pipeline_wiring tests.test_work15_execution_coordinator
echo "=== DEPLOY MARKET EVIDENCE HOOK ONLY ==="
sudo -n systemctl restart work15-shadow-receiver.service
sleep 2
systemctl is-active --quiet work15-shadow-receiver.service
echo "MARKET_RECEIVER_ACTIVE=YES"
echo "=== BROKER REAL READ-ONLY DEMO RESPONSES, ONE SDK LOGIN ==="
"$PY" -m scripts.work15_broker_response_bridge --contract MNQZ26 --seconds 8
echo "=== ADMISSION VERDICT ==="
echo "MARKET_MATCH_EVIDENCE=HOOK_DEPLOYED_NOT_YET_OBSERVED"
echo "BROKER_SDK_READS=REQUESTED_METADATA_ONLY"
echo "BROKER_ACCOUNT_AUTHORITY=NOT_ATTESTED"
echo "PRODUCTION_BAR_CLOCK_ROLL=NOT_ATTESTED"
echo "ORDERS_SENT=0"
echo "MARKET_BROKER_READ_BATCH_COMPLETE"
