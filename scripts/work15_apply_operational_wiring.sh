#!/usr/bin/env bash
# Existing VM/services only. No package upgrade, key rotation or order release.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(git branch --show-current)" = work15-programgarden-model-inference-20261018
PY="${WORK15_PYTHON:-.venv-work15/bin/python}"
"$PY" -m unittest -q tests.test_work15_protection_admission_attestation tests.test_work15_protective_transport_staging tests.test_work15_operational_wiring tests.test_work15_tc_callback_bridge tests.test_work15_signal_service_regression
sudo -n "$PY" scripts/work15_deploy_operational_wiring.py "$@"
