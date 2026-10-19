#!/usr/bin/env bash
# Single Work15 gate-2/3 run. Does not restart systemd or change models/ledger.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
P=.venv-work15/bin/python
if [[ ! -x "$P" ]]; then echo "BLOCKED: work15 Python venv missing"; exit 3; fi
echo "[Gate 2/6] Checking pandas parquet engine requirement..."
if ! "$P" -c 'import pyarrow; import pyarrow.parquet' >/dev/null 2>&1; then
  echo "Missing/unusable pyarrow: installing required open-source package into work15 venv only."
  "$P" -m pip install --only-binary=:all: 'pyarrow>=15'
fi
"$P" -c 'import pandas as pd, tempfile; from pathlib import Path; d=Path(tempfile.mkdtemp()); pd.DataFrame({"a":[1]}).to_parquet(d/"probe.parquet"); print("PARQUET_ENGINE_READY")'
echo "[Gate 2/6] Compiling and running the complete isolated research provider test set..."
"$P" -m py_compile scripts/work15_official_rss.py scripts/work15_multisource_collect.py scripts/work15_macro_news_intake.py scripts/work15_pit_join_audit.py tests/test_work15_multisource_diagnostics.py
"$P" -m unittest tests.test_work15_multisource_diagnostics tests.test_work15_official_rss tests.test_work15_multisource_collect tests.test_work15_unified_preflight tests.test_work15_provider_discovery tests.test_work15_macro_news_intake tests.test_work15_pit_join_audit -v
echo "[Gate 3/6] Performing ONE isolated full provider refresh..."
set +e
"$P" -m scripts.work15_multisource_collect
code=$?
set -e
echo "WORK15_COLLECTOR_EXIT_CODE=$code (2 means some providers failed, snapshot retained)"
echo "WORK15_GATES_4_TO_6_NOT_STARTED; execution_permitted=false"
