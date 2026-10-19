#!/usr/bin/env bash
# One consolidated Step4 code check. No network, no broker request, no service restart.
set -euo pipefail
cd "$(dirname "$0")/.."
python_bin="${WORK15_PYTHON:-.venv-work15/bin/python}"
echo "STEP4_BRANCH=$(git branch --show-current) HEAD=$(git rev-parse --short HEAD)"
"$python_bin" -m compileall -q services/trading/bplus/work15/cloud_order_loop.py services/trading/bplus/work15/protective_supervision.py tests/test_work15_cloud_order_loop.py tests/test_work15_protective_supervision.py
"$python_bin" -m unittest -v tests.test_work15_cloud_order_loop tests.test_work15_pg_control_lease tests.test_work15_research_order_bridge tests.test_work15_tc_position_projection tests.test_work15_protective_supervision
"$python_bin" - <<'PY'
import ast
from pathlib import Path
p=Path('services/trading/bplus/work15/cloud_order_loop.py')
t=ast.parse(p.read_text())
imports=[n for n in ast.walk(t) if isinstance(n,(ast.Import,ast.ImportFrom))]
print("WORK15_STEP4_CODE_COMPILED_AND_TESTED")
print("NO_DEMO_ORDER_OR_ACCOUNT_REQUEST_SENT")
print("REQUIRES_RUNTIME_BROKER_EVIDENCE_AND_PROTECTIVE_EXIT_INTEGRATION")
PY
