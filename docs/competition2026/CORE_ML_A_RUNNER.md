# Core ML A runner — offline research only

Python 3.12, one CPU thread, requirements-mnq.txt (LightGBM 4.6.0, XGBoost 3.1.1, sklearn 1.8.0). No account credentials, network requests or order clients in these runners. XGBoost native **Booster** save/load avoids the sklearn 1.8 wrapper's `_estimator_type` incompatibility. JSON forest inference does not load pickle or learner libraries. Float32 threshold/input rounding is reproduced in pure math for CodeNode.

```bash
python -m pip install -r requirements-mnq.txt
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m services.trading.bplus.quant.core_ml \
  --archive data/runtime/competition2026/realdata_closeout \
  --out data/runtime/competition2026/core_ml_a_new_frozen_run
```

The archive directory is the previous supplied real-data package: research_rows.jsonl.gz, data_manifest.json, feature_dictionary.json, study_report.json. Their hashes and old report binding are verified; the raw MNQ database remains immutable. The original 54,000 minutes are not re-collected. A new output directory is mandatory; an existing plan cannot be overwritten. Old final labels and intersecting 60m outcomes are removed. **All remaining history is development evidence**, including rows omitted by older filters; no new blind test is invented.

The **full** frozen plan in the separate package contains every train/evaluation timestamp. `core_ml_a_plan.json` in Git is its small summary, with separate full-plan and summary hashes. The CLI fits 24 final research bundles (4 families × 3 horizons × 2 available feature sets) and 144 outer WFO bundles. Each fit has two chronological inner OOF blocks, training-only preprocessing/screening, then a separately purged chronological calibration set. Tree return targets are in basis points internally and exported in fractional-return units; classifiers use true direction labels. Ridge primary return and Logistic primary probability-to-train-return conversion remain distinct. Adverse heads use train-only Ridge. Forecast intervals are empirical **marginal** calibration residuals, without conditional-coverage or stationarity guarantees. Calibration is retrospective, never a validated realtime probability.

```bash
# Recompute existing WFO predictions/metrics and four actual-data refits;
# no tuning or final-holdout consumption.
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m services.trading.bplus.quant.core_ml.replay \
  --archive data/runtime/competition2026/realdata_closeout --study data/runtime/competition2026/core_ml_a_new_frozen_run
# Fixed 15m technical four-family next-open OHLC development simulation.
python -m services.trading.bplus.quant.core_ml.postprocess \
  --archive data/runtime/competition2026/realdata_closeout --study data/runtime/competition2026/core_ml_a_new_frozen_run
```

Offline OHLC replay is separate from full B+ G5 acceptance: same two-bar confirmation, dynamic integer sizing, next open, stop-first, gaps and E0 risk machinery. No full real NQ/news/C+ context exists. The real fitted model + actual numeric snapshot also passes to the existing selector/Fake engine with an explicitly synthetic engine context and empty approved registry: FLAT, zero fills. Neither simulator grants model approval.

## Forward research evidence

The training CLI freezes an **example** model ledger after the examined archive frontier, with zero observations. For a separately selected/frozen research model:

```bash
python -m services.trading.bplus.quant.core_ml.forward freeze --ledger new_forward.sqlite3 --model MODEL.json --plan plan.json
python -m services.trading.bplus.quant.core_ml.forward record --ledger new_forward.sqlite3 --model MODEL.json --input observed_feature_snapshot.json
python -m services.trading.bplus.quant.core_ml.forward outcome --ledger new_forward.sqlite3 --input matured_label_row.json
python -m services.trading.bplus.quant.core_ml.forward status --ledger new_forward.sqlite3
```

Record before outcomes mature, within 60 seconds of the decision; require measured receipt evidence for every supplied feature. Reject old timestamps, model changes, duplicate predictions/outcomes, missing receipt, premature or postdicted outcomes. The harness never polls accounts or sources; future authorized **data-only** collectors can supply files. Outcome evaluation/adequate independent sample collection remains pending; SQLite is local append-only by this API, not a tamper-proof external time authority. Final evidence still needs provider timestamps, contract/session/roll review and release review. Never change a model and retain the same forward test as independent evidence.

## Genuine NQ import boundary

```bash
python -m services.trading.bplus.quant.core_ml.nq_import --csv vendor_nq_1m.csv --manifest vendor_manifest.json
```

Required manifest: provider, source_url, license_reference, source_sha256, roll_policy_id, adjustment_policy_id, bar_label=UTC_CLOSE, source_role=NQ_CONTINUOUS_ANALYTICAL. Rows: close_time_utc, received_at, available_at, instrument=NQ_CONTINUOUS, underlying_contract (actual NQ expiry), roll_policy_id, adjustment_policy_id, open/high/low/close/volume. Complete 5/10/15/60m aggregation rejects gaps and mixed constituents. As-of basis requires contemporaneous unadjusted NQ + actual MNQ; it never approves order-price mapping. **Importer acceptance is not independent vendor certification.** Genuine history, daily/weekly series, ≥200 completed daily sessions and actual NQ-feature incremental ML remain BLOCKED, not replaced by Yahoo daily auxiliary data or MNQ.

## Regressions and offline CodeNode

```bash
python -m pytest -q tests/trading tests/test_axis2_stage1.py
cd terminal
npm test
npm run typecheck
npm run build
npx playwright test
# In a separate ProgramGarden environment:
python scripts/validate_core_ml_programgarden.py
```

News/full models are UNAVAILABLE without actual admissible NewsItem export. News context extraction/event clocks are typed fixture scaffolds only; no trained financial NLP or learned dynamic gate. Output artifacts contain research models, not approved releases. REAL_PIT registry rejects them. NO_TRADE is the operating selection. External LS DEMO/real account calls and order operations remain prohibited, including after Oct19 without separate approval.
