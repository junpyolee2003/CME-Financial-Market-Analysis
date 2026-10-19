#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
.venv-work15/bin/python -m unittest tests.test_work15_p1_p2_integrated_broker tests.test_work15_p1_p2_live_readonly_probe -v
echo '=== one LS DEMO read-only broker+TC observation; no order TRs ==='
.venv-work15/bin/python -m scripts.work15_p1_p2_live_readonly_probe --seconds 25
