# R1 Forward / genuine NQ / CFA value-up closeout — 2026-10-16

**Implemented and executed research, not a trading release. Operating result: INSUFFICIENT_EVIDENCE. Approved models0; external broker/account/order requests0.** Only competition-mnq-2026 changes; MNQ-only eventual execution, -6% SOFT_PAUSE/-10% HARD_LOCKOUT and all protective/RiskGate controls remain unchanged. No LS DEMO/real account access, keys, order, cancel, amendment, position call or execution activation. Oct19 does not activate anything.

Current phase: **R1 / S1 data engineering + S2 quantitative research**. Engineering milestone estimates: overall **about55%**, S1 **about80%**, S2 **about80%**. Same roadmap weights: S0 70×15%, S1 80×15%, S2 80×20%, S3 20×15%, S4 70×15%, S5 5×10%, S6 20×10% =54.5%, rounded to nearest5% =55%. S1/S2 improve for tested source collection/session tooling and actual bounded ML/ensemble research; S5 does **not** improve without independent observations. These are subjective engineering/validation estimates, not profit probabilities or readiness to trade. Other stages unchanged. R1 engineering implemented; external data acceptance remains blocked.

Baseline HEAD8546e7a14537f508fe094c26982e5cca6313edae. Required R1 order, handoff, A closeout/runner and CFA roadmap read. Previous 16,252,483-byte model/data package remains available and unchanged (SHA c3af865ccb044b34c16a3e3bdf0925727ab1b2096b7a68bd41d7bec389d61410). Original MNQ SQLite remains ce2abc14dc4abb96b4ed2563f7b4f9973707bdb309757f1da8ad13683287193f. No repeat LS tick probes/minute collection. Gold/NASDAQ100/teammate refs, frozen research, A models and original datasets were not changed. [Input/code/result manifest](r1_manifest.json).

## Stage progress basis

| Area | Weight | Estimate | Evidence and remaining acceptance |
|---|---:|---:|---|
| S0 Axis1 analysis/dashboard | 15% | 70% | Existing collection/model/dashboard; genuine NQ/PIT acceptance unresolved, unchanged |
| S1 Stage1 data/QA/PIT | 15% | 80% | Tested measured-receipt collector, session/roll/NQ tooling; actual source/calendar/NQ/complete PIT still blocked |
| S2 core quantitative ML | 20% | 80% | Four actual families, CFA8 WFO, fixed ensembles, attribution and matched baseline replay; future/generalization evidence missing |
| S3 financial NLP/gating | 15% | 20% | Existing bridge/interfaces retained; actual news0, trained NLP/gating not implemented, unchanged |
| S4 B+/RiskGate/FakeBroker | 15% | 70% | Existing independent guards and offline parity retained; full real C+/G5 integration incomplete, unchanged |
| S5 independent OOS/G0–G5 | 10% | 5% | Fresh observations0, independent final0, approved0; unchanged |
| S6 hosted/PG/competition adapter | 10% | 20% | Offline PG passes; no hosted worker/account transport acceptance, unchanged |

Engineering weighted sum54.5% → about55%; readiness/profitability remain separate BLOCKED judgements. The same prior weights are retained; additional code and developmental fits do not advance S5.

## Evidence-based acceptance

| Item | Engineering | Actual evidence |
|---|---|---|
| Actual previous package and MNQ archive | PASS | Raw54,000; prior accepted1m53,994; complete5m8,568; reused4,301 development rows and exactly2,325 common evaluation times/model |
| Forward freezer / collector | PASS | Three fixed A TECH Ridge models and hashes/transform/source/calendar/cost/target plan frozen before fresh observations; source-agnostic file-stream CLI implemented, finite foreground run, stop/status/lease and restart/idempotency |
| Actual Forward capture | **BLOCKED** | Live received0, preregistered actual forecasts0, matured actual outcomes0; publisher/receiver min/max and age distribution null because no authorized real feed was provided |
| Forward isolation | PASS | Append-only raw/revisions/audit/forecast/outcomes, individual5/15/60m maturity, future/stale/missing receiver/contract/session/roll/conflict/duplicate guards; date and SEALED_FORWARD masks reject future rows in both archival ML fitters even under scope aliases |
| Provider connectivity | CONDITIONAL | Two official CME public pages HTTP200 with measured request/receipt/hash. These are **information pages**, not a subscribed quote stream or historical minute export. No protected source authentication/account query performed |
| Genuine NQ continuous history | **BLOCKED** | Verified real minute rows0, six-month coverage unestablished, actual constituent/roll/adjustment manifest absent, paired real NQ/MNQ rows0; no NQ incremental ML claim |
| NQ importer/calendar/roll/basis | PASS engineering / CONDITIONAL source | Hash/tick/volume/minute-grid inputs, completed5/10/15/60m; explicit Chicago UTC session day/week aggregation and complete-week contracts; daily MA200 insufficient-history null; unknown roll fails; same-expiry unadjusted pair guard. Tests use named synthetic fixtures, not certified market data |
| Macro/news PIT | BLOCKED/UNCHANGED | Original101-source classification remains; historical receipts/LS clock/session/roll certification unresolved. No new actual news export0; Gold bridge preserved; no news/full or NLP training claimed |
| CFA8 actual ML | PASS execution / CONDITIONAL interpretation | Twelve new final +72 outer saved models (four families ×5/15/60m), same6 WFO/2,325 timestamps; train-only fitting, separate calibration and no old966/1,017 excluded rows or forward input |
| Ensembles / errors / importance | PASS development research | Seven static rule comparisons; identical rules also evaluated from A's72 TECH bundles to isolate feature effects. Same-target average; cross-horizon15m payoff veto only, no naive return rescaling. Error correlations, train-median ΔMAE attribution and observable-regime drift included |
| Actual saved-model replay / refits | PASS | All72 new outer bundles replayed with identical individual model metrics; four actual15m refits reproduce exact final model hashes; native save/reload and JSON inference from existing core fitter |
| B+ / FakeBroker / PG | PASS offline / full real G5 BLOCKED | Real CFA snapshot and fitted model with explicitly synthetic full engine context, empty approved registry→FLAT, quantity0/fills0; existing hard exits/reconciliation/risk precede new evidence. Offline PG40 total cases including6 new ensemble cases; no broker nodes |
| Profitability / release | **BLOCKED** | Best development mean60m has2 losing folds, no separately calibrated mixture, no independent future outcomes, incomplete PIT/real full C+ and no multiplicity-adjusted release. All operating selections NO_TRADE |

The user-confirmed official notice that MNQ is tradeable through the competition LS API is accepted and is **not** an unresolved contest-support blocker. Missing licensed data inputs in this Work and later adapter/hosting acceptance are separate matters. This Work does not access competition accounts.

## Source acquisition and precise blockers

[CME public MNQ quotes](https://www.cmegroup.com/markets/equities/nasdaq/micro-e-mini-nasdaq-100.quotes.html) explicitly describes delayed data. Its accessible HTML is not a verified minute producer. [CME DataMine API](https://www.cmegroup.com/datamine/datamine-api.html) documents authenticated access to purchased/entitled history. [Databento live](https://databento.com/docs/api-reference-live) and [historical](https://databento.com/docs/api-reference-historical) require API-key data authentication. No source credentials were supplied/read or used, and no purchase/subscription was made. [Continuous symbology](https://databento.com/docs/standards-and-conventions/symbology) maps actual constituents and uses unadjusted prices; roll-calendar/OI/prior-volume selection needs original mapping and policy evidence. A documentation fetch is not entitlement or download success.

[Source/probe audit](r1_sources.json) preserves source URL, actual request/receipt UTC, HTTP status/body hash and **market_observations0**. Existing Yahoo daily auxiliary6,565 rows remain excluded from genuine NQ minute and MA200 certification. Current source barriers: authorized live MNQZ26 data-only producer/export; authorized NQ minute CSV plus constituent/adjustment/roll evidence; trusted complete UTC CME session calendar; optional actual Gold NewsItem history. Supply these data artifacts/license evidence rather than account credentials. No attempt was made to access LS protected feeds or account APIs.

## Forward implementation and limits

See [R1_RUNNER.md](R1_RUNNER.md) for executable run/status/stop and file schemas. Three simple A Ridge TECH research horizons were chosen independently of any new forward outcome; models and preprocessing/hash, feature version, contract/roll policy, costs and decision clock are frozen. **Missing-source run actually executed** and records LIVE_DATA_BLOCKED_NO_AUTHORIZED_SOURCE, actual counts0 and no installed background worker. It did not start an imaginary feed.

Collector stamps actual local first receipt; producer receipt, provider publication, exchange close, snapshot decision, future end, label availability and outcome recording remain distinct. Unknown publication stays null. Completed original bars only; late/backfill/future/invalid tick/contract/revision data quarantined, first duplicate receipt retained, gap/session/roll boundaries reset. Old feature/history corrections inhibit new forecasts and pending labels. Raw and sealed records are immutable through normal SQLite writes; raw/event hash chains detect changes, with restart-safe freezes and a renewable single writer lease. This is not external cryptographic time/source attestation. Real-mode records require a valid Ed25519 signature from a pinned producer public key; unsigned/tampered records are rejected. This authenticates that exporter, not exchange truth or license rights; independent source/key review remains required. Production code loads no private signing key.

After35 complete5m bars, existing causal5m/15m technical generation yields an as-of snapshot; macro/news remain missing. Targets are explicitly **bar-close-to-close**, with actual receipt delay recorded; outcome insertion waits for both received end data and decision+horizon to have elapsed. Never claim fills at the old close. Individual5/15/60m outcomes reject missing/changed/rolled/session-crossing paths. A later correction cannot overwrite a sealed outcome; audit/quality review remains required. Restart resumes raw/dedup/pending label processing, and missed preregistrations cannot be backfilled. File-only producer connection means no credentials/network/order clients exist in the collector. No persistent hosted service/scheduler is deployed; foreground worker stops with the run.

## Actual CFA development experiment

CFA hypotheses follow the user-approved source-controlled roadmap; the full user PDF was not independently re-read/rehosted in this Work. No book performance is imported into MNQ.

Frozen experiment: one8-feature augmentation, four learners, three horizons,12 final/72 outer fits, unchanged two train-only parameter candidates, six existing A development folds, 2,325 matched evaluation timestamps. Features:15/60m TSMOM, risk-normalized15/60m momentum,20-bar skew, downside volatility20, abnormal volume against prior20, observed shock z against prior volatility. Existing realized vol20 retained. Segment reset and actual completed-bar windows; zero denominators/insufficient history missing. Max24 supervised features/train-only imputation/winsorization/standardization and separate200-row calibration reused. These conditional archival features do not certify historical receiver PIT.

The entire previously examined archive remains exposed. Old966 and all1,017 excluded rows do not enter this new training/evaluation; no new final holdout is invented. All new learning is on4,301 development rows. Nominal horizons5/15/60 target actual MNQZ26; NQ/QQQ/Binance never substituted. Source data/version/plan/model hashes saved. [Frozen small plan summary](r1_plan.json) links full plan hash; full timestamp plan and output models are in the separate data package.

### Individual learners vs same-calendar A TECH baselines

Fixed1 MNQ, E0$100,000, close-to-close research, $3 estimated roundtrip cost ($1/side plus1tick/side). LS tariff/margin/fill reliability not verified. USD net sums disjoint WFO windows; MDD/CVaR are **maximum per-fold diagnostics**, not stitched continuous marked equity. Full metrics include MAE/Brier/turnover/session/trend; chance Brier0.25 is a mathematical comparison, not a fabricated missing feature or trading probability. NO_TRADE=0; A's always-long/momentum references reused only on identical WFO times.

| Horizon/CFA8/learner | Trades | Net1x USD | Net2x USD | Net4x USD | Δ2x vs A TECH | Max fold MDD | Max fold CVaR95 USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| 5:CFA8:ridge | 1066 | -2731.50 | -5929.50 | -12325.50 | -210.50 | 1.378% | 114.95 |
| 5:CFA8:logistic | 673 | -1055.00 | -3074.00 | -7112.00 | -522.00 | 0.742% | 120.89 |
| 5:CFA8:lightgbm | 572 | 296.00 | -1420.00 | -4852.00 | -154.50 | 0.522% | 137.33 |
| 5:CFA8:xgboost | 484 | -691.50 | -2143.50 | -5047.50 | 41.00 | 0.674% | 153.00 |
| 15:CFA8:ridge | 644 | -2390.00 | -4322.00 | -8186.00 | -872.50 | 1.216% | 213.33 |
| 15:CFA8:logistic | 523 | -2551.50 | -4120.50 | -7258.50 | -1150.00 | 1.367% | 231.10 |
| 15:CFA8:lightgbm | 484 | -1429.50 | -2881.50 | -5785.50 | 1076.50 | 1.030% | 186.10 |
| 15:CFA8:xgboost | 462 | -2600.00 | -3986.00 | -6758.00 | -723.50 | 1.393% | 206.30 |
| 60:CFA8:ridge | 199 | -1837.00 | -2434.00 | -3628.00 | -395.00 | 1.205% | 445.00 |
| 60:CFA8:logistic | 196 | 656.50 | 68.50 | -1107.50 | 152.50 | 0.987% | 317.75 |
| 60:CFA8:lightgbm | 184 | -2370.50 | -2922.50 | -4026.50 | -916.50 | 1.034% | 398.75 |
| 60:CFA8:xgboost | 194 | -413.00 | -995.00 | -2159.00 | 1393.00 | 1.070% | 301.00 |

Four of12 improve their2x net over the matching A individual learner, eight worsen. 60m Logistic improves from -$84 to +$68.50 at2x, but is -$1,107.50 at4x; insufficient evidence. More features do not force adoption. [Machine-readable comparisons](r1_summary.json).

### Static ensemble rules vs identical rules on A models

| Rule | Net1x USD | Net2x USD | Net4x USD | A same rule2x USD | Δ2x CFA vs same rule |
|---|---:|---:|---:|---:|---:|
| 5:EQUAL_MEAN_SAME_TARGET | -866.00 | -2471.00 | -5681.00 | -2835.00 | 364.00 |
| 15:EQUAL_MEAN_SAME_TARGET | -3246.00 | -4848.00 | -8052.00 | -4618.50 | -229.50 |
| 60:EQUAL_MEAN_SAME_TARGET | 1824.50 | 1230.50 | 42.50 | -2205.00 | 3435.50 |
| 15:SIGN_AGREEMENT_5_15_60:ridge | -3537.00 | -5094.00 | -8208.00 | -4066.50 | -1027.50 |
| 15:SIGN_AGREEMENT_5_15_60:logistic | -2853.00 | -3999.00 | -6291.00 | -2188.50 | -1810.50 |
| 15:SIGN_AGREEMENT_5_15_60:lightgbm | -882.00 | -1833.00 | -3735.00 | -1913.50 | 80.50 |
| 15:SIGN_AGREEMENT_5_15_60:xgboost | -680.00 | -1619.00 | -3497.00 | -1908.50 | 289.50 |

**60m equal mean is a development finding only**: +$1,824.50 /+$1,230.50 /+$42.50 at1/2/4x; A's same-rule2x -$2,205. Two of6 folds lose even at1x and2x. The ensemble has no independently fitted probability calibrator, mixture interval is an unvalidated envelope, and repeated comparisons are not family-wise adjusted. Individual and ensemble observations overlap through target horizons; no independent event-count claim. It cannot be promoted or used for orders.

5/15/60m sign agreement only vetoes entry for a **15m payoff**; it never averages returns of different horizons. Baseline15m numeric forecasts are retained on abstention (not replaced with false zero-return forecasts). Same-target mean combines only identical horizon/time/feature-snapshot forecasts; all versions/hashes and flags remain RESEARCH. Full learned news gating remains deferred.

[Error matrices](r1_error_correlations.json) contain within-model cross-horizon and within-horizon cross-learner errors. These correlations reflect overlapping targets and are not evidence of independent alpha. [Feature importance](r1_importance.json) is train-median counterfactual replacement ΔMAE on15m development folds; not SHAP or causal interpretation. Never-selected features are marked unavailable. [Regime stability](r1_regime_stability.json) uses only current MA20 sign and fixed0.001 volatility threshold, with train/evaluation coverage/means/std, no target-derived regimes.

Separate15m CFA two-confirmation next-open OHLC diagnostics exist in the full report, reusing original stop-first/gap/integer risk code. They are not equivalent to close-to-close labels or a real full-layer C+/G5 simulator. Real CFA model+snapshot reaches the existing empty-registry Fake engine with explicitly synthetic surrounding context and producesFLAT/0 fills: [receipt](r1_fake_shadow.json). No research candidate gains APPROVED status.

## Verification and delivery

Local Python trading+Stage1 **336 passed**. Next tests/typecheck/production build executed; final CI confirms exact counts. Existing backend244 passed locally with one historical-object test unavailable; full-history CI runs245. Local Chromium binary remains unavailable from previous Work, so CI's installed Chromium is the browser acceptance evidence. ProgramGarden pure offline legacy/core/new R1 cases execute without credentials or broker nodes. [PG receipt](r1_pg_parity.json). Four real15m refits reproduce hashes: [receipt](r1_actual_refits.json); all72 outer models replay: [receipt](r1_replay.json); A72 model same-rule comparison: [receipt](r1_baseline_comparison.json); [combined report binding](r1_report_receipt.json).

Changes: new `quant/r1` collector/CLI/calendar/NQ pipeline/CFA features/research/replay/portable rules/status; strengthened legacy/core Forward and training exclusion; same-expiry/tick NQ import guards; read-only FastAPI and Next R1 monitor; regression/CodeNode scripts and workflow. Frozen A code outputs/models and old research artifacts are not overwritten. Source-controlled code/tests/small summaries only; large data/model outputs supplied separately.

## GitHub commit / CI

Final tested code: [ad1489c27744c8c26b2c746f5e342ea7dfd30bf0](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/commit/ad1489c27744c8c26b2c746f5e342ea7dfd30bf0). Main implementation e9aa438fcf08ddb431cb130b1067c06a9731bb05; subsequent cdc032b70d18c99b4c72cb8628704546d6e6a08e enforces legacy horizon maturity,563623beb0f3a440b6f375d90d357c8b04ac75d8 requires producer signatures, and ad1489c rejects accidental source credentials before persistence. All on competition-mnq-2026, no force update. Concurrent user handoff/contest-MNQ updates preserved.

[CI38892771348](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/38892771348): **4/4 SUCCESS**, fetched final run, jobs and decoded logs. Trading310, Stage1 26, backend/API245, Next64, Chromium7; typecheck/build PASS; ProgramGarden40 offline cases (legacy9+B+12+numeric5+core8+R1six). [Machine-readable CI receipt](r1_ci.json). Backend local244+one unavailable historical-object test is distinguished from CI245. Browser acceptance is CI, not local execution. CI exercises synthetic engineering scenarios and historical checked-in evidence; actual model fitting/replay receipts above supply the archival market-data evidence. No CI or browser success implies live provider access.

Final delivery documentation follows as a documentation-only commit using this tested code as parent; its skip-CI marker does not change executable sources.


Separate actual-data/model delivery: `CME_R1_Forward_NQ_CFA_2026-10-16.zip` — 35,435,467 bytes,227 entries; SHA256 `950474baa0a22c2820aa1afb1daf0240f789e4d45bda90ea5f745a2627e828e1`. ZIP integrity and every listed entry SHA256 verified. [Package receipt](r1_package.json). Contains original normalized research archive, R1 actual development/model/outer prediction outputs, immutable A TECH comparison bundles, blocked Forward freeze and CI/input/result receipts. Repository source code stays in GitHub; no large data/model files, account keys or CFA PDF committed. Package README supplies exact replay/comparison/refit commands and marks actual Forward/NQ/news0, research only/approved0. [Runner and contracts](R1_RUNNER.md).

## Next Work priority / unblock condition

**First obtain a reviewed, licensed MNQZ26 data-only producer plus actual UTC CME session calendar**, freeze a new source-bound run before receipt, and collect sufficient future bars/outcomes without any account connection or orders. Need at least35 complete5m warmup and then5/15/60m outcome maturity; zero current live rows cannot certify performance. Authorized NQ chain export with roll/adjustment/source evidence enables actual paired NQ ablation; original Gold receipt/body/revision export enables later R2. Source/rights/calendar changes require a new frozen run. Adequate independent outcomes, provider clock/session/roll review, stable net/tail performance and G0–G5 review remain required; the contest deadline never overrides them.
