#!/usr/bin/env bash
# One deployment for existing Cloud AI only. Never sends LS orders.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(git branch --show-current)" = "work15-programgarden-model-inference-20261018"
PY="${WORK15_PYTHON:-.venv-work15/bin/python}"
"$PY" -m compileall -q services/trading/bplus/work15
"$PY" -m unittest -q tests.test_work15_binary_direction tests.test_work15_sparse_live_features tests.test_work15_four_family_live tests.test_work15_macro_news_shadow_ingest tests.test_work15_current_alfred_receipts tests.test_work15_research_order_bridge tests.test_work15_protective_executor tests.test_work15_market_evidence_status
sudo -n systemctl restart work15-ai.service
systemctl is-active --quiet work15-ai.service
echo "WORK15_AI_API_DEPLOYED=YES"
echo "PROGRAMGARDEN_SIGNAL_ROUTE=/v1/programgarden/signal"
echo "LS_DEMO_ORDERS_SENT=0"
echo "PG_WORKFLOW_NOT_CHANGED_BY_SCRIPT=YES"
