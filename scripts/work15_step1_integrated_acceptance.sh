#!/usr/bin/env bash
# Work15 step-1 consolidated acceptance: one SSH invocation, no API requests or order sends.
set -euo pipefail
cd "$(dirname "$0")/.."
python_bin="${WORK15_PYTHON:-.venv-work15/bin/python}"
"$python_bin" -m compileall -q services/trading/bplus/work15/research_order_bridge.py tests/test_work15_research_order_bridge.py
"$python_bin" -m unittest -v \
  tests.test_work15_research_order_bridge \
  tests.test_work15_signed_sdk_dispatch \
  tests.test_work15_ls_demo_integration_boundary \
  tests.test_work15_ls_demo_wire_and_events
printf '%s\n' "WORK15_STEP1_OFFLINE_ACCEPTANCE_DONE; no broker request; no orders"
