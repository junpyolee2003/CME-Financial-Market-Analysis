# Axis 2 Stage 2 Core ML A — closeout, 2026-10-16

**Engineering: PASS within the A-scope implemented below. Empirical operating release: BLOCKED / INSUFFICIENT_EVIDENCE. Approved strategies 0; external account access/requests/orders 0.** MNQ ONLY. This Work did not access LS DEMO or real accounts. Oct19 does not activate anything.

Current phase: **S2 Axis2 Stage2 core ML**. Rough engineering/validation progress **overall ≈55%, S2 ≈75%**. These are subjective milestone estimates, not probability of profitability or execution readiness. Using the user's roadmap weights: S0 70, S1 75, S2 75, S3 20, S4 70, S5 5, S6 20 → weighted 52.75%, rounded to nearest 5% ≈55%. External data and independent final evidence prevent 100%. [Roadmap](AXIS1_AXIS2_AXIS3_PROGRESS_ROADMAP_2026-10-16.md).

Starting HEAD a9dce28044dae509bd7baa507ea903d531afbd21; latest pre-commit recheck 49c32a0c9605fdd67689acb3f394ef3c1104755d. Concurrent roadmap/handoff changes preserved. Changes target competition-mnq-2026 only; original Gold, NASDAQ100, teammate branches, raw database and frozen v1 artifacts are preserved. Source/code/input hashes: [manifest](core_ml_a_manifest.json). Commit and CI receipts are added below after remote verification.

## Acceptance by evidence

| Requirement | Status | Actual evidence and limit |
|---|---|---|
| Stage1 engineering/importer reuse | PASS | Original 54,000 minutes preserved; prior accepted 53,994 1m, completed 8,568 5m / 2,535 15m, 5 revision conflicts and unfinished bars remain quarantined |
| Exploratory actual MNQ research | PASS | Existing 5,318 BROAD / 4,830 CLEAN21 rows reused; 4,301 development rows, 1,017 excluded from all new fitting/evaluation |
| Stage1 operating PIT | BLOCKED | Chicago close-label hypothesis, provider clock/session/roll, backfill receipts and macro availability assumptions remain uncertified |
| Ridge / Logistic | PASS (fit/replay) | Actual MNQ labels; 5/15/60m × TECH / TECH_MACRO, six common WFO blocks; separate train/OOF/calibration |
| LightGBM 4.6.0 | PASS (fit/replay) | Actual regressor and classifier fitting, bounded trees, native save/reload and pure JSON inference parity; no installation-only claim |
| XGBoost 3.1.1 | PASS (fit/replay) | Actual fits, native Booster JSON save/reload, float32-safe tree walker; sklearn 1.8 wrapper save incompatibility avoided through native Booster |
| New final test | BLOCKED | Old 966 plus intersecting target intervals prohibited across scopes/instrument aliases; all existing archive already examined; zero independent final rows |
| Forward harness | PASS engineering / CONDITIONAL evidence | Frozen local append-only API, measured receipt, prerecording, maturity and duplicate guards; **zero actual forward observations**; no automatic collector/account calls |
| Genuine NQ continuous | BLOCKED | No admissible intraday vendor export or constituent/roll manifest. Offline importer + complete 5/10/15/60m aggregation/basis guards tested with explicitly synthetic fixtures |
| NQ daily/weekly/MA200 and incremental ML | BLOCKED | Yahoo 6,565 daily auxiliary rows are not verified CME continuous intraday/constituent history and were excluded; no false MA200/6-month claim |
| Macro | CONDITIONAL | 23 actually observed archived macro/cross-asset features within 67 observed names overall; retrospective availability assumptions preserved, not actual historical PIT certification |
| News/FULL | BLOCKED / UNAVAILABLE | Real NewsItem archive 0; Gold bridge preserved; no news-free copy labeled news-trained |
| News context/event scaffolds | PASS engineering | Typed headline/body/permitted-article evidence spans, actual/consensus field boundary, conflict/rumor/missing abstention and event clock transitions; trained NLP/gating deferred |
| B+ research selector / exact FakeBroker | PASS offline / CONDITIONAL full context | Candidate-specific cost/uncertainty/adverse valuations; all research candidates rejected; real model+numeric snapshot with explicitly synthetic engine context → FLAT / 0 fills |
| Next-open OHLC research | CONDITIONAL | Fixed 15m TECH four-family development replay, 2 bars, next-open, stop-first, integer MNQ risk; full real NQ/news/C+ and G5 parity **not established** |
| G0–G5 release / profitability | BLOCKED | No independent final PIT test, no robust cost-stressed development edge, insufficient independent events. Registry promotion denied |
| Account/order transport | LOCKED | No external account/position/order requests. Future exact active MNQ allowlist still needs separate acceptance and explicit activation approval |

## Frozen protocol and actual sample scope

Purge/embargo use **UTC elapsed time**, all available target intervals up to 60m, optional cross-split event IDs and contract/gap-safe prior Stage1 labels. Every outer training/calibration outcome ends at least 60m before the next evaluation. The final 60m of each evaluation block is excluded to prevent outcomes crossing into the following block. No row-count-only gap shortcut. Known event/roll duplicates are guarded where metadata exists; absent official event/roll evidence remains a blocker.

Two expanding inner OOF blocks select from two parameters per learner; each inner fit independently fits median imputation, missing indicators, 1% train-only winsor bounds, supervised screening (max24) and standardization. Refit on training only, then separate 200-row chronological sigmoid calibration, with an additional time purge. Tree constraints: 48 trees, depth3, leaves7 (LightGBM), minimum child support64/32, learning rate .04, L1 .1, L2 candidates10/50, fixed seed20261016, one thread. Linear alpha candidates .1/10. All final bundles remain EXPLORATORY_RETROSPECTIVE / RESEARCH / execution_permitted=false. Calibrated probabilities and residual intervals are descriptive retrospective diagnostics, not realtime validated probabilities; marginal residual coverage is not a conditional-coverage guarantee.

The 6 evaluation blocks share **2,325 timestamps per model**. Train is BROAD history, validation uses the same CLEAN21 calendar intersection for all models/groups. This is not a new broad-vs-clean training sensitivity experiment. Per-session/trend/liquidity/volatility diagnostics exist; actual rollover and independently timed news-event strata are unavailable. The original 146-name dictionary and masks/provenance survive; 67 names have actual observations, up to24 selected per fit. New predictors use actual MNQZ26 labels/price levels only, never relabeled NQ.

| Fold | First evaluation UTC | Last evaluation UTC | Rows | Pre-calibration input rows |
|---|---|---|---:|---:|
| 1 | 2026-09-24T02:35:00+00:00 | 2026-09-25T15:35:00+00:00 | 387 | 1829 |
| 2 | 2026-09-25T16:45:00+00:00 | 2026-09-29T10:35:00+00:00 | 387 | 2225 |
| 3 | 2026-09-29T11:45:00+00:00 | 2026-10-01T05:35:00+00:00 | 387 | 2625 |
| 4 | 2026-10-01T06:45:00+00:00 | 2026-10-02T20:00:00+00:00 | 390 | 3025 |
| 5 | 2026-10-05T01:45:00+00:00 | 2026-10-06T14:45:00+00:00 | 387 | 3439 |
| 6 | 2026-10-06T15:55:00+00:00 | 2026-10-08T09:45:00+00:00 | 387 | 3825 |

Old exposed interval: 2026-10-08 16:15 UTC through 2026-10-14 21:00 UTC including max outcomes. All new development rows end before its beginning; all remaining later archive rows are excluded as well. The globally shipped guard rejects old intervals even in a fresh ledger or renamed scope. Other reserved outcome intervals are protected in SQLite independent of scope, feature/model hash and contract string. No old holdout outcomes are used in this experiment, including OHLC replay. Previous +$58 / 11-trade -$9 remain exposed historical facts only. A final research bundle's storage/reload probe uses a later feature snapshot **without evaluating its outcome**.

Full plan hash `772cd5a2a9494eaefdd6c7609aedf618d3467241716d0cd0f1de8da97619466f`; archive data hash `5ccd589bf3233ce6ffecb4d9266cf512c8e89cbe91feb77aa81835480509bc0d`; report hash `1d230cb745b7580d32f1371a48ba2381b110ab4fff5b9d7aeea362af45918e21`. The Git [plan summary](core_ml_a_plan.json) has its own hash; the separate package contains the complete frozen timestamp plan. [Incremental ablation](core_ml_a_ablation.json), [Full small metrics](core_ml_a_metrics.json), [UI summary](core_ml_a_summary.json), [actual refit/replay receipt](core_ml_a_replay.json), [offline replay summary](core_ml_a_offline_summary.json).

## Actual model comparison — development WFO, not new final OOS

Single actual MNQ contract, fixed1 MNQ, E0 $100,000, close-to-close research labels. Round trip research assumption: $1 commission per side +1 tick slippage per side = $3/contract, **unverified LS tariff**. Summed net across disjoint WFO windows. MAE is fractional return; Brier is weighted by evaluation rows. MDD/CVaR columns are **maximum per-fold diagnostics**, not a stitched marked-to-market portfolio backtest. Trade counts/turnover and probability reliability bins, ECE/log loss, adverse errors, coverage and strata are retained in machine-readable metrics. No-trade baseline is zero. Always-long and simple momentum are evaluated on identical windows in the full report.

| Horizon / group / learner | Trades | Net USD 1x | Net USD 2x | Net USD 4x | Return MAE | Brier | Max fold MDD | Max fold CVaR95 USD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 5:TECHNICAL:ridge | 1084 | -2467.00 | -5719.00 | -12223.00 | 0.000435 | 0.2517 | 1.560% | 127.60 |
| 5:TECHNICAL:logistic | 609 | -725.00 | -2552.00 | -6206.00 | 0.000432 | 0.2520 | 0.591% | 115.81 |
| 5:TECHNICAL:lightgbm | 562 | 420.50 | -1265.50 | -4637.50 | 0.000432 | 0.2507 | 0.728% | 132.00 |
| 5:TECHNICAL:xgboost | 530 | -594.50 | -2184.50 | -5364.50 | 0.000432 | 0.2518 | 0.868% | 152.33 |
| 5:TECH_MACRO:ridge | 1184 | -3553.50 | -7105.50 | -14209.50 | 0.000436 | 0.2521 | 1.538% | 156.00 |
| 5:TECH_MACRO:logistic | 704 | -1224.00 | -3336.00 | -7560.00 | 0.000433 | 0.2521 | 0.811% | 141.29 |
| 5:TECH_MACRO:lightgbm | 581 | -293.00 | -2036.00 | -5522.00 | 0.000432 | 0.2507 | 0.524% | 117.83 |
| 5:TECH_MACRO:xgboost | 577 | -958.50 | -2689.50 | -6151.50 | 0.000433 | 0.2511 | 0.819% | 146.20 |
| 15:TECHNICAL:ridge | 647 | -1508.50 | -3449.50 | -7331.50 | 0.000752 | 0.2532 | 1.161% | 211.67 |
| 15:TECHNICAL:logistic | 469 | -1563.50 | -2970.50 | -5784.50 | 0.000741 | 0.2532 | 1.145% | 196.63 |
| 15:TECHNICAL:lightgbm | 489 | -2491.00 | -3958.00 | -6892.00 | 0.000743 | 0.2526 | 1.769% | 181.10 |
| 15:TECHNICAL:xgboost | 479 | -1825.50 | -3262.50 | -6136.50 | 0.000745 | 0.2516 | 1.165% | 204.63 |
| 15:TECH_MACRO:ridge | 668 | -4748.50 | -6752.50 | -10760.50 | 0.000760 | 0.2533 | 1.612% | 193.83 |
| 15:TECH_MACRO:logistic | 489 | -1449.50 | -2916.50 | -5850.50 | 0.000743 | 0.2533 | 0.879% | 198.63 |
| 15:TECH_MACRO:lightgbm | 465 | -1692.50 | -3087.50 | -5877.50 | 0.000744 | 0.2525 | 1.337% | 210.60 |
| 15:TECH_MACRO:xgboost | 460 | -2549.00 | -3929.00 | -6689.00 | 0.000741 | 0.2547 | 1.385% | 216.75 |
| 60:TECHNICAL:ridge | 199 | -1442.00 | -2039.00 | -3233.00 | 0.001528 | 0.2758 | 0.929% | 407.75 |
| 60:TECHNICAL:logistic | 196 | 504.00 | -84.00 | -1260.00 | 0.001477 | 0.2758 | 0.762% | 288.00 |
| 60:TECHNICAL:lightgbm | 194 | -1424.00 | -2006.00 | -3170.00 | 0.001472 | 0.2762 | 1.454% | 324.25 |
| 60:TECHNICAL:xgboost | 192 | -1812.00 | -2388.00 | -3540.00 | 0.001473 | 0.2784 | 1.074% | 324.25 |
| 60:TECH_MACRO:ridge | 197 | -1117.00 | -1708.00 | -2890.00 | 0.001580 | 0.2677 | 1.200% | 400.25 |
| 60:TECH_MACRO:logistic | 197 | -1361.00 | -1952.00 | -3134.00 | 0.001492 | 0.2677 | 1.587% | 440.50 |
| 60:TECH_MACRO:lightgbm | 180 | -1560.00 | -2100.00 | -3180.00 | 0.001462 | 0.2628 | 0.964% | 512.50 |
| 60:TECH_MACRO:xgboost | 175 | -1563.00 | -2088.00 | -3138.00 | 0.001451 | 0.2668 | 1.293% | 407.75 |

**Result: 22/24 lose at1x, all24 lose at2x and4x.** At1x, 5m TECH LightGBM +$420.50 becomes -$1,265.50 at2x; 60m TECH Logistic +$504 becomes -$84. No consistent improvement justifies adoption. Macro and tree complexity do not force inclusion. All horizons select NO_TRADE. This repeated-comparison development exercise is not multiplicity-adjusted independent confirmation.

Separate next-open OHLC (15m TECH): Ridge36 trades +$81 (2x -$27), Logistic22 +$31.50 (2x -$34.50), LightGBM31 +$113 (2x +$20,4x -$166), XGBoost28 +$19.50 (2x -$64.50). All have tiny event counts and incomplete real full-context C+; LightGBM's +$20 at2x is **not** release evidence. These are different entry/exit/quantity rules from close-to-close labels. The existing approved selector rejects all research models, irrespective of these hypothetical values. No external execution occurred.

## Verification and reproducibility

- Actual native tree reload error0; portable arithmetic errors are checked against declared tight floating-point tolerances. Saved JSON reproduces output exactly.
- **144 saved outer bundles replayed with identical metrics/prediction hashes**, plus actual 15m TECH refits for each of Ridge/Logistic/LightGBM/XGBoost exactly reproduce final model hashes. No second holdout consumption.
- Python trading + Stage1, API fault/immutability tests; Next tests/typecheck/production build; offline ProgramGarden legacy and new tree/selector cases run. Final counts and CI linked below.
- Local browser attempt: Chromium binary unavailable, so all six browser launches failed locally. No local browser success claimed. GitHub CI installs Chromium and is the browser acceptance source.
- Local backend: 244 passed; frozen-artifact comparison requires absent historical Git object f84de286..., so one local test was unverified (initial attempt failed). CI's full checkout runs all245; no frozen artifact was overwritten.
- Development diagnostics v1/v2/v3 are retained separately, not reported as final evidence: fixed native persistence/float threshold compatibility, small-return tree-unit scaling, and outer-block boundary protection. Final v4 alone supplies reported metrics. No thresholds/parameters chosen from old final labels.

Commands, dependency versions and forward/vendor input contracts: [CORE_ML_A_RUNNER.md](CORE_ML_A_RUNNER.md). Source and immutable original hashes: [manifest](core_ml_a_manifest.json). Separate model/data package includes actual input research rows, 24 final +144 fold bundles, native tree files, full plan, metrics, replay receipts and forward ledger. Large private raw data/models are not committed to GitHub.

## Remaining acceptance and next priority

Highest priority: freeze candidate/feature versions and collect genuinely future **data-only**, measured-receipt MNQ observations and matured outcomes using the forward harness; obtain independently reviewed NQ constituent/roll/time history and real news export where authorized. Completion requires adequately sampled untouched outcomes, cost stress/baseline/tail-risk stability, official session/roll/receipt checks and G0–G5 review. Advanced financial NLP and learned gating remain a separate later phase. Do not activate LS DEMO, read real accounts or send any orders.

## GitHub delivery / CI receipt

Execution commit: `cfd30839062bbddec8ea867c1b8fe03b064e510f` ([GitHub](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/commit/cfd30839062bbddec8ea867c1b8fe03b064e510f)).

[CI 38884275056](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/38884275056): **4/4 jobs SUCCESS**. Trading Python283, Stage1 26, backend full-history245, Next62, typecheck/build PASS, Chromium6, ProgramGarden34 (legacy9+B+12+numeric5+core8) all pass. Local historical-object/browser limitations are resolved for CI acceptance, not relabeled local successes. [Machine-readable CI receipt](core_ml_a_ci.json).

Final closeout update contains documentation/derived ablation receipts only and uses [skip ci]; the above execution commit is the code whose complete CI ran. No source or model was changed after this successful run. Actual-data fits/replay were executed separately in Work; CI uses clearly identified synthetic fixtures and does not claim to retrain inaccessible private archives.


Separate data/model package: `CME_Core_ML_A_2026-10-16.zip`, 16,252,483 bytes, 210 entries, SHA256 `c3af865ccb044b34c16a3e3bdf0925727ab1b2096b7a68bd41d7bec389d61410`. Archive contents and every entry hash verified; actual source/model input lineage preserved. Raw SQLite, secrets and account/session files are not included or committed.
