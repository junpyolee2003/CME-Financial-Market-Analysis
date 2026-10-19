#!/usr/bin/env bash
# Work15 P2 integrated offline acceptance; no network, order API or service restart.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
.venv-work15/bin/python -m unittest \
 tests.test_work15_ls_durable_offline_engine \
 tests.test_work15_ls_restart_risk \
 tests.test_work15_ls_offline_execution \
 tests.test_work15_ls_order_boundary \
 tests.test_work15_shadow_safe_failure \
 tests.test_work15_shadow_p0_diagnostic \
 tests.test_work15_ls_broker_read_adapter \
 tests.test_work15_readonly_orders_fills -v
echo '=== P0 latest read-only snapshot (not part of P2 approval) ==='
.venv-work15/bin/python -m scripts.work15_shadow_p0_diagnostic
echo '=== P2 transport remains blocked ==='
.venv-work15/bin/python - <<'PY'
import json
from services.trading.bplus.work15.ls_order_boundary import evaluate
print(json.dumps(evaluate({"source":"FROZEN_WORK14_PRICE_SHADOW","execution_permitted":False,"contract":"MNQZ26","side":"HOLD","signal_id":"offline-integration-no-order"}),indent=2))
PY
