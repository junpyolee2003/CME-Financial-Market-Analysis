#!/usr/bin/env bash
# Integrated next action: new P0 tests, scoped SHADOW diagnostic activation,
# and fixed P1/P2 state report. No broker order calls or frozen assets changed.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
.venv-work15/bin/python -m unittest tests.test_work15_p0_activate_diagnostics tests.test_work15_shadow_safe_failure -v
echo '=== activate new fixed-code P0 diagnostics: one SHADOW service only ==='
.venv-work15/bin/python -m scripts.work15_p0_activate_diagnostics --restart-shadow
echo '=== P0 latest research status ==='
.venv-work15/bin/python -m scripts.work15_shadow_p0_diagnostic
echo '=== P1/P2 execution remains prohibited ==='
.venv-work15/bin/python - <<'PY'
import json
from services.trading.bplus.work15.ls_order_boundary import evaluate
r=evaluate({"source":"FROZEN_WORK14_PRICE_SHADOW","contract":"MNQZ26",
            "side":"HOLD","execution_permitted":False,"signal_id":"research-disabled-final"})
print(json.dumps({"broker_transport_implemented":r["actual_transport_implemented"],
"execution_permitted":r["execution_permitted"],"orders_sent":r["orders_sent"],
"blocker_count":len(r["blockers"])},indent=2))
PY
