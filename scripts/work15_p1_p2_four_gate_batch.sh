#!/usr/bin/env bash
# Work15 P1/P2 all-four integrated broker observation and recovery gate
set -Eeuo pipefail
cd "$(dirname "$0")/.."
.venv-work15/bin/python -m unittest tests.test_work15_full_paper_observation tests.test_work15_p1_private_authority -v
.venv-work15/bin/python -m scripts.work15_p1_p2_full_live_readonly --seconds 25
