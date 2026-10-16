# Continuity checkpoint — core ML A, 2026-10-16

Primary result: [closeout](AXIS2_STAGE2_CORE_ML_A_CLOSEOUT_2026-10-16.md), [runner](CORE_ML_A_RUNNER.md), [manifest](core_ml_a_manifest.json), [metrics](core_ml_a_metrics.json), [replay](core_ml_a_replay.json), [offline integration](core_ml_a_offline_summary.json).

Actual MNQZ26 immutable raw54,000; accepted1m53,994; complete5m8,568/15m2,535. BROAD5,318/CLEAN21 4,830 reused. New core experiment excludes1,017 rows (old966 plus label intersections/later examined archive), uses4,301 development rows. 6 purged common WFO blocks /2,325 evaluation timestamps per model, two inner expanding OOF blocks per fit, separate200-row calibration. 24 final +144 fold bundles across four model families (Ridge/Logistic/LightGBM4.6.0/XGBoost3.1.1), 5/15/60m TECH/TECH_MACRO. Native save/reload + pure JSON inference,144 saved-model WFO replays identical and four actual-data refits identical. Full plan/report/model hashes are in the linked artifacts.

Close-to-close cost1x22/24 negative, cost2x24/24 negative. Positive1x5mTECH LightGBM +420.50 →2x -1265.50;60mTECH Logistic +504→2x -84. No adoption, all operating horizons NO_TRADE. Different 15mTECH next-open OHLC research: Ridge36/+81,Logistic22/+31.50,LightGBM31/+113,XGBoost28/+19.50; LightGBM2x +20 but4x -166 and full real C+/NQ/news/G5 unavailable. Never claim independent OOS profitability from these development diagnostics.

Global UTC exposure guard bans published966 outcome interval regardless scope/instrument aliases/fresh DB; same target intervals globally reserved across feature/version changes. No new unseen history: final0, forward observations0. Local forward ledger freezes before data, requires measured receipts, prerecording within60s, mature labels and no duplicate/corrected outcomes; no source polling or broker account access.

Genuine NQ continuous intraday0; Yahoo daily auxiliary excluded. Offline vendor importer supports distinct genuineNQ identity/roll/adjustment + completed5/10/15/60m and basis guards, but independently reviewed continuous chain, daily/weekly/MA200 and incremental ML remain blocked. Actual NewsItem export0; NEWS/FULL unavailable; Gold read-only bridge preserved. Typed full-body context conflict/evidence/event clock scaffolds only; learned financial NLP/gating deferred.

B+ selector rejects all RESEARCH candidates; actual numeric snapshot + real fitted model reaches empty-registry exact Fake engine in explicitly synthetic context, FLAT0fills. Existing hardstop/TP, integer risk, -6/-10, confirmation/C+, reconciliation, duplicates remain independently tested. PG offline core tree+selector8 cases plus legacy9/B+12/numeric5. Hosted broker not verified. External account/order calls0, real-account access prohibited, DEMO access prohibited this Work, October19 not activation authorization.

Tests: Python trading+Stage1 309 pass; Next62 + typecheck/build pass; local backend244 pass/1 unavailable historical Git object; local browser binary missing (six failed launches), CI Chromium required. Remote commit and final CI results appended below after verification. Overall engineering progress≈55%, S2≈75%, subjective milestone estimates only. S0 70/S1 75/S2 75/S3 20/S4 70/S5 5/S6 20 by roadmap weights. Operating PIT BLOCKED, approved strategies0.

Next priority: genuinely future measured-receipt data-only evaluation with frozen models and enough independent outcomes; authorized genuine NQ/roll/news source artifacts. Retain all locks and do not reuse spent archive as unseen. Do not implement advanced NLP/gating ahead of sufficient data, do not force weekly trades or promote research models.

Execution commit: `cfd30839062bbddec8ea867c1b8fe03b064e510f` ([GitHub](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/commit/cfd30839062bbddec8ea867c1b8fe03b064e510f)).

[CI 38884275056](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/38884275056): **4/4 jobs SUCCESS**. Trading Python283, Stage1 26, backend full-history245, Next62, typecheck/build PASS, Chromium6, ProgramGarden34 (legacy9+B+12+numeric5+core8) all pass. Local historical-object/browser limitations are resolved for CI acceptance, not relabeled local successes. [Machine-readable CI receipt](core_ml_a_ci.json).

Final closeout update contains documentation/derived ablation receipts only and uses [skip ci]; the above execution commit is the code whose complete CI ran. No source or model was changed after this successful run. Actual-data fits/replay were executed separately in Work; CI uses clearly identified synthetic fixtures and does not claim to retrain inaccessible private archives.


Separate data/model package: `CME_Core_ML_A_2026-10-16.zip`, 16,252,483 bytes, 210 entries, SHA256 `c3af865ccb044b34c16a3e3bdf0925727ab1b2096b7a68bd41d7bec389d61410`. Archive contents and every entry hash verified; actual source/model input lineage preserved. Raw SQLite, secrets and account/session files are not included or committed.
