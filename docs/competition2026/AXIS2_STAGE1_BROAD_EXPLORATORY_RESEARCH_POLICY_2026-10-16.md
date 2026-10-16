# Axis 2 Stage 1 — User-authorized broad ML research use (2026-10-16)

**USER DECISION: BROAD RESEARCH ACCESS AUTHORIZED; DO NOT LIMIT EXPLORATORY ML ONLY TO 21 CLEAN SESSIONS.**

**READ CAREFULLY:** This is a user policy decision on the **scope of exploratory dataset access**, not independently verified release-time provenance, proven ML predictive validity, G0–G5 approval, or real broker activation. Previous `SCOPED_PRICE` research publication and clean-span audit remain reproducible baseline/comparison data, **not a cap** on raw research access.

## Requested change and concrete implementation contract

The user directly requested use of the whole available Stage1 research corpus and allowing the quantitative/ML pipeline to detect anomalous/outlier observations, rather than blocking model development over vendor-clock uncertainty. Therefore:

1. **Stage 1 engineering / data inventory and exploratory research development: ACCEPTED.** Permit supervised/unsupervised exploratory experiments on all **available** archived MNQZ26 original 54,000 source-minute observations (retaining 5 conflicted timestamp variants as quarantine/provenance, not duplicating them as independently trustworthy samples), post-roll 31,809 conditional merged minutes, other historical series and team research inputs, **provided all are source-tagged, as-of labeled and assigned quality/PIT status**.
2. **All accessible research features may be studied.** Use gold/silver/WTI/NG, interest rates, DXY, VIX/VXN, macro, original regime and archived news/features in diagnostic, descriptive, hypothetical or retrospective experiments with accurate per-feature labels. However, if historical availability is unproved, segregate such columns as `RETROSPECTIVE_NOT_PIT_VERIFIED`: they must not be used for `PIT_VALID_OOS` claims or G0-approved production predictors. Avoid merging a revised observation into pre-release decisions.
3. **Use automated data-quality filters**, predeclared with model/feature versioning: missingness masks, provider amendments, duplicate timestamps/news IDs, outlier candidate flags, incomplete candle checks, date-specific market-closed classification, thin-contract liquidity, roll bridges, quarantine ledger, train-only fitted scalers/anomaly thresholds, held-out OOS tests. Crucially, an automated outlier model does not prove timezone/DST mapping, missing first-published vintages, completed-bar timing, or true broker receipt timestamps.
4. **Protect raw evidence.** Preserve original immutable data and excluded records with reason codes. No invented price candles, no forward/back fills across gaps/sessions/rolls, no deletion of unusual but real event-driven market moves just because a model marks them as outliers. Use robust loss/winsorization only under prespecified causal study policies.
5. **No leakage**: as-of feature snapshot and target separation; actual historical announcement receipt and revisions must be available before each backtest decision. An `EXPLORATORY_RETROSPECTIVE` trial may compare hypothetical features but must be reported separately from an as-of-safe trial; do not credit it as trading evidence.
6. **Benchmark against clean 21-session subset**: broad corpus exploratory experiments versus strictly regular 21 clean sessions and other source-quality partitions. Explicitly report sensitivity of parameters, purported signal, and data acceptance to missingness/roll/clock conventions. Use time-order validation, regime/event stress, net fees and slippage. Do not assume more samples imply more genuine signal.
7. **Two independent output states:**
   - `STAGE1_ENGINEERING_ACCEPTED_AND_BROAD_EXPLORATORY_RESEARCH_PERMITTED` may be asserted as **user-authorized research scope**.
   - `PIT_CERTIFIED_FOR_DECISION_TIME`, `PRODUCTION_MODEL_APPROVED`, `STRATEGY_OOS_EDGE_PROVEN`, `DEMO_EXECUTION_PERMITTED` remain **false/unverified** until supported by actual evidence and separate approved release version. Do not change the existing global `research_approved=false` / `execution_permitted=false` flags in existing schemas because downstream code may interpret those as a production-grade safety gate.
8. **Not a blocker to Work**: Stage2 ML development, feature extraction, candidate training and retrospective research must continue rather than wait on more repetitive 1-minute timestamp probes. Model registry must reject unverified retrospective studies from execution/promoted status. Only manual authorization and hard operational gate release can ever permit authorized competition demo orders, and never real-account activity.

## Historical factual ground truth retained

- Delivered Stage1: 54,000 original MNQZ26 archived bar observations, 31,809 conditional post-roll 1m joined rows, 6,356 5m/2,116 15m, 101 series classified: 2 `PIT_READY`, 25 `CONDITIONAL`, 74 `NOT_PIT_SAFE`.
- Full cross-check three completed trade-minute windows: 1,294/1,294 tick prices aligned with `BAR_CLOSE`; start-label mismatch 459; LS observed `timediff=-14` matched Chicago-Korea at observation date. This is strong observational support **not** proof of all DST or provider labeling settings.
- Archived CPI first-release series historically evidentiary, other source vintage/receipt incomplete. Explicitly retain that distinction.
- The 21 clean-session restricted dataset (28,980/5,796/1,932 1m/5m/15m) remains the preferred **higher-confidence subset** for sensitivity analysis, but no longer sets the exploratory-access limit.

## Concurrent Work handoff

This record is isolated on `stage1-parallel-evidence-20261016-scopeqa` and must not overwrite `competition-mnq-2026` while separate Stage2 Work is running. After Work finishes, review its latest model/data interfaces and integrate this user-policy update **as research access only**, leaving order execution locked and actual strategy approval tied to evidence. Source archives are not uploaded to GitHub; avoid secrets/credentials.

**Decision summary:** All **available** Stage 1 inputs can be included in appropriately flagged **exploratory research**, not necessarily included as trustworthy causal predictors; production ML/OOS and orders still require valid time/availability and risk proof. Automatic anomaly filtering assists QA but cannot convert non-PIT information into historically known facts.
