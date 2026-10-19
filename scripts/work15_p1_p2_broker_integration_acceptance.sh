#!/usr/bin/env bash
# One-shot Work15 P1/P2 integrated BROKER ADAPTER acceptance.
# No live broker orders, websocket or account operations in this script.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
.venv-work15/bin/python -m unittest tests.test_work15_p1_p2_integrated_broker -v
.venv-work15/bin/python - <<'PY'
import json
from services.trading.bplus.work15.ls_demo_sdk_adapter import ORDER_TRS,TC_CHANNELS
from services.trading.bplus.work15.ls_broker_command_journal import BrokerCommandJournal
print(json.dumps({"status":"P1_P2_INTEGRATED_SOURCE_ACCEPTANCE",
 "tr_codes":list(ORDER_TRS.values()),"tc_channels":list(TC_CHANNELS),
 "order_sdk_request_wiring":"IMPLEMENTED_BUT_DISPATCH_DISABLED",
 "tc_live_subscription":"IMPLEMENTED_UNATTESTED",
 "broker_reconciliation":"BLOCKED_UNTIL_VERIFIED_SNAPSHOT",
 "restart_unknown_replay":"BLOCKED",
 "orders_sent":0,"execution_permitted":False},indent=2))
PY
