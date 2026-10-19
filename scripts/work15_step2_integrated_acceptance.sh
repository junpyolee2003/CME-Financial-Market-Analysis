#!/usr/bin/env bash
# Step 2 consolidated offline test: one VM invocation, no broker I/O.
set -euo pipefail
cd "$(dirname "$0")/.."
python_bin="${WORK15_PYTHON:-.venv-work15/bin/python}"
"$python_bin" -m compileall -q services/trading/bplus/work15/ls_tc_position_projection.py services/trading/bplus/work15/ls_full_paper_observation.py tests/test_work15_tc_position_projection.py
"$python_bin" -m unittest -v \
 tests.test_work15_tc_position_projection \
 tests.test_work15_tc_durable_recovery \
 tests.test_work15_full_paper_observation \
 tests.test_work15_p1_p2_integrated_broker
printf '%s\n' "WORK15_STEP2_OFFLINE_ACCEPTANCE_DONE; existing private journal not modified; no broker/order request"
