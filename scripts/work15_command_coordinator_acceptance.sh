#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
.venv-work15/bin/python -m unittest \
 tests.test_work15_ls_demo_command_coordinator \
 tests.test_work15_ls_demo_wire_and_events \
 tests.test_work15_ls_paper_transport_interface \
 tests.test_work15_ls_demo_integration_boundary -v
.venv-work15/bin/python - <<'PY'
import json
from services.trading.bplus.work15.ls_demo_command_coordinator import DemoCommandCoordinator
c=DemoCommandCoordinator()
print(json.dumps({"status":"P1_P2_OFFLINE_COMMAND_COORDINATOR",
 "sdk_live_order_transport":False,"brk_account_reconciled":False,
 "failed_order_retry_automated":False,"orders_sent":0,
 "execution_permitted":False},indent=2))
PY
