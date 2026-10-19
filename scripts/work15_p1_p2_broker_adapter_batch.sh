#!/usr/bin/env bash
# One integrated P1/P2 boundary + SDK contract inventory acceptance. No LS order calls.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
.venv-work15/bin/python -m unittest \
 tests.test_work15_ls_order_contract_inventory \
 tests.test_work15_ls_paper_transport_interface \
 tests.test_work15_ls_demo_integration_boundary \
 tests.test_work15_ls_broker_read_adapter -v
echo '=== installed LS SDK order TR schema names; no order/network calls ==='
.venv-work15/bin/python -m scripts.work15_ls_order_contract_inventory
echo '=== P1/P2 order transport remains disabled ==='
.venv-work15/bin/python - <<'PY'
import json
from services.trading.bplus.work15.ls_paper_transport_interface import LSOfflineTransport,PaperInstruction
x=LSOfflineTransport()
r=x.inspect(PaperInstruction("offline-test-20261019-no-transmit","MNQZ26","BUY",1))
print(json.dumps({"status":r["status"],"tr":r["intended_tr"],
 "blocker_count":len(r["blockers"]),"orders_sent":r["orders_sent"],
 "execution_permitted":r["execution_permitted"]},indent=2))
PY
