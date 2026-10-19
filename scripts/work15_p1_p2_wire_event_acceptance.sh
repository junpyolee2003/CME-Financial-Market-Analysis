#!/usr/bin/env bash
# Single P1/P2 offline adapter acceptance; never invokes order APIs.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
.venv-work15/bin/python -m unittest \
 tests.test_work15_ls_demo_wire_and_events \
 tests.test_work15_ls_order_contract_inventory \
 tests.test_work15_ls_paper_transport_interface \
 tests.test_work15_ls_demo_integration_boundary \
 tests.test_work15_ls_broker_read_adapter -v
echo '=== LS paper integration contract status ==='
.venv-work15/bin/python - <<'PY'
import json
from services.trading.bplus.work15.ls_demo_wire_and_events import OfflineBrokerEventLedger,TR_FIELDS
from services.trading.bplus.work15.ls_paper_transport_interface import LSOfflineTransport,PaperInstruction
transport=LSOfflineTransport()
preview=transport.inspect(PaperInstruction("work15-offline-only-batch-20261019","MNQZ26","BUY",1))
print(json.dumps({"status":"P1_P2_OFFLINE_ADAPTER_ACCEPTANCE",
 "order_tr_contracts":sorted(TR_FIELDS),
 "event_channels":sorted(OfflineBrokerEventLedger().counts),
 "order_transport":"NOT_IMPLEMENTED",
 "broker_reconciliation":"NOT_ATTESTED",
 "orders_sent":0,"execution_permitted":False,
 "preview_blocker_count":len(preview["blockers"])},indent=2))
PY
