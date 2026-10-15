# Axis 2 Stage 1 A/B/C runner

All commands below are offline by default. No broker package, account lookup,
order/cancel or position API is invoked. Source attachments are read-only.
Install `python -m pip install -r requirements-stage1.txt` (Python 3.12).

```bash
python -m services.axis2_stage1.runner \
  --db '/absolute/path/ls_mnq_history_staging.sqlite3' \
  --candidate '/absolute/path/MNQZ26_1m_conditional_candidate.csv' \
  --price-only '/absolute/path/MNQZ26_stage1_price_only_PIT_candidate.csv' \
  --release-manifest '/absolute/path/MNQZ26_stage1_release_manifest.json' \
  --evidence-dir '/absolute/path/evidence' \
  --out-dir '/absolute/path/new-release' \
  --baseline-head b090c58cd8dbd3f65837236dcd25e4070f37a26f
python -m services.axis2_stage1.verify '/absolute/path/new-release'
python -m pytest -q tests/test_axis2_stage1.py tests/trading
```

Use the actual attached filenames, which may have `(1)` or `(2)` suffixes.
The delivered ZIP contains cached `evidence/cpi_08122026.html`,
`cpi_09112026.html`, `cpi_10142026.html`, CME hours/specification pages, and
`release/` artifacts. Cached evidence is required by default. Only explicit
`--fetch-evidence` permits public HTTP fetches of these fixed official URLs;
this does not collect LS bars/ticks or access an account. An offline rerun
uses the exact cached HTML bytes and verifies the original candidate hash.

Inputs and outputs have SHA256; gzip timestamps are zero. Run into a second
empty output directory and compare release manifests to verify identical
output bytes. Dependency ranges permit installation; the delivery also
records the exact Python/package versions used. Different library versions
may serialize differently, so compare pinned environment metadata too.

The join adapts the supplied `mnq_axis1_pit_join.py`. It fixes dropped CSV flags,
requires registered evidence hashes, handles revisions by observation period,
and cannot promote an older observation merely because it was revised later.
Publication-time history is separate from unavailable historical feed receipt.
Registry TTL is 60 days and leaves explicit null/missing flags when exceeded.

Only two official archived CPI NSA index series are admitted. Table 1's three
observation months are versioned for each publication, giving 18 event records.
The admission scope is historical **public** availability with publication +60s
research buffer. It is not a measured feed delay or historical system receipt.
No seasonally adjusted revised series, current FRED file, date-only ALFRED file,
news score, model prediction, Yahoo/Binance proxy is silently substituted.

Use dictionary roles to select predictors. `target_*` columns are labels and
must never enter predictors. Train/validation/test use chronological whole
sessions, with a 15-minute purge and 15-minute embargo. Overnight gaps can
make the actual purge row count zero because future target bars do not exist.
5/15m bars and their targets are separate resolutions, never 5/10-day forecasts.

Every discontinuity starts a new segment. Aggregation requires all input minute
bars; completed-bar context cannot carry across a segment. Sessions with 1,380
bars match only the regular template; this is not special-calendar certification.
All output rows retain `research_approved=false` and `execution_permitted=false`.
The final decision intentionally remains **BLOCKED** until vendor clock,
special-hours/no-trade policy and contract rollover limitations are resolved.

Real OHLCV, publication-event CSVs and HTML evidence are delivered separately,
not committed. CI uses clearly synthetic fault fixtures and no secrets.
