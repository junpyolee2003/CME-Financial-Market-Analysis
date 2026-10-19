#!/usr/bin/env bash
# ONE batch for Work15 ProgramGarden control plane. No API keys printed.
# No broker requests, no order transmission, no VM service restarts.
set -euo pipefail
cd "$(dirname "$0")/.."
python_bin="${WORK15_PYTHON:-.venv-work15/bin/python}"
"$python_bin" -m compileall -q \
 services/trading/bplus/work15/pg_control_lease.py \
 services/trading/bplus/work15/service.py \
 tests/test_work15_pg_control_lease.py
"$python_bin" -m unittest -v tests.test_work15_pg_control_lease
"$python_bin" - <<'PY'
from pathlib import Path
source=Path("services/trading/bplus/work15/service.py").read_text()
required=("/v1/control/status","/v1/control/start","/v1/control/heartbeat","/v1/control/stop")
assert all(s in source for s in required)
assert "control.close()" in source
print("PROGRAMGARDEN_CONTROL_API_SOURCE_PRESENT: 4 endpoints")
print("PAPER_ORDER_TRANSPORT_NOT_STARTED; NO_BROKER_API_CALLS")
PY
printf '%s\n' 'WORK15_STEP3_CONSOLIDATED_OFFLINE_ACCEPTANCE_DONE'
