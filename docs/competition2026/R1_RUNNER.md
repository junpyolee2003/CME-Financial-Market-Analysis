# R1 runner — measured file-stream collection and bounded archival research

No LS/real/DEMO account API, keys, order or network client is imported by the collector. An authorized independent **market-data-only producer** must append normalized JSONL to a local file. This run had no such feed, no entitled NQ vendor export, and zero real forward/NQ/news observations. Public CME pages responded HTTP200 as information pages only. DataMine requires entitled authentication/purchased history; Databento live/history requires data credentials. No authentication/subscription/purchase was performed. Provider documentation and precise blockers: `r1_sources.json`.

```bash
python -m pip install -r requirements-mnq.txt
# Current actual result when a feed/calendar/input are not provided:
python -m services.trading.bplus.quant.r1 run --models data/runtime/competition2026/core_ml_a_v4/models --out NEW_BLOCKED_DIRECTORY
# After a separately reviewed data-only producer and calendar are provided:
python -m services.trading.bplus.quant.r1 run --models BASELINE/models --source source.json --calendar calendar.json --input observations.jsonl --out NEW_CAPTURE_DIRECTORY --seconds 3600
python -m services.trading.bplus.quant.r1 status --out NEW_CAPTURE_DIRECTORY
python -m services.trading.bplus.quant.r1 stop --out NEW_CAPTURE_DIRECTORY
```

This is a bounded foreground worker, **not a deployed persistent service or perpetual scheduler**. It appends first local receipt (not producer/backfill time), immutable raw revisions and hash-chained audit events; keeps duplicate first receipt unchanged; guards one writer with a lease; has stop/status and resume by idempotent raw identity. Partial JSONL lines wait for newline. On restart old observations cannot produce late/postdicted predictions. If a crash occurred between raw receipt and forecast registration, that missed prediction is not backfilled. Mature labels resume from already preregistered snapshots. Local clock/files/SQLite are **not external tamper-proof receipt attestation**. Real-mode input requires an Ed25519 record signature against the pinned producer public key. The worker never loads a private key. This authenticates the configured exporter, not exchange truth or license rights; independent provider/key review and time attestation remain required.

The frozen plan binds the three fixed **A TECH Ridge research** models (5/15/60m), model and preprocessing hashes, feature versions, source/license evidence, UTC calendar, contract, target clock, costs and no-order policy. Source, contract, calendar or model changes need a **new output run**, not mutation of an existing freeze. Missing-source freeze is a blocked preparation, not an activated collector. All `research_approved`, `registry_approved`, `execution_permitted` flags stay false.

`source.json`: `source_id`, `source_url` (HTTPS identity, no credentials/query), `license_reference`, `evidence_sha256` (64 hex characters), `rights_reviewed`, `max_lag_seconds` (default30), `producer_public_key_hex` (32-byte Ed25519 public key,64 hex characters, required outside fixtures), and `fixture` (true means **all live counters stay0**). LS domains/account/order paths are rejected. No authorization token belongs in this file. Unknown fields, credential-bearing URLs and query strings are rejected before configuration persistence. Evidence/configuration is not automatic provider certification. Each real JSONL record has `signature_hex`: Ed25519 over canonical UTF-8 JSON of all record fields except the signature (sorted keys, comma/colon separators, finite values). Unsigned, tampered or unidentified real records are rejected. Private signing keys stay outside this worker.

Each JSONL line: `source_id`, `contract=MNQZ26`, `interval_minutes=1`, `bar_close_time_utc`, `provider_published_at` (nullable), optional `producer_received_at`, numeric `open/high/low/close/volume`, `revision=0`, `complete=true`. The collector stamps **its own** received/first_seen times. Require completed minute UTC grid, valid quarter-point OHLC/integer volume, authorized source, trusted session, no future publish/receiver clock and lag≤30sec. Unknown source/contract, late receipt, corrections and conflicts are quarantined. Unknown publisher time remains null, never fabricated. This is not operating PIT certification.

After35 completed5m bars within a continuous contract/session segment, the existing causal technical generator builds measured-receipt 5m/15m snapshots. Macro/news remain missing. Forecasts are stored before outcomes, with frozen research versions. Targets are **bar-close-to-close**, with explicitly recorded decision receipt delay; outcome recording waits until both source end receipt and actual decision+horizon have elapsed. They are not entry/exit fills. 5/15/60m outcomes are sealed individually, reject gaps/session/roll/revision contamination, and never get corrected in place. Later source corrections retain raw/prediction history and require quality review. Changing a timestamp/source label cannot feed new forward data into either archival ML fitter: post-archive target time or `SEALED_FORWARD` data is rejected. Future retraining requires a new reviewed protocol.

## Genuine NQ vendor CSV workflow

```bash
python -m services.trading.bplus.quant.r1.nq_pipeline --csv vendor_nq_1m.csv --manifest vendor_manifest.json --calendar trusted_sessions.json --roll constituent_rolls.json --mnq-csv actual_mnq.csv --out NEW_NQ_DIRECTORY
```

The baseline importer still requires provider/source URL/license/hash/roll policy/adjustment policy and `bar_label=UTC_CLOSE`, distinct NQ underlying contract, measured receipt and availability. Raw-source UTC bar-start timestamps must be converted according to verified vendor definitions **before import**. Do not silently treat start labels as closes.

Calendar manifest: `timezone=America/Chicago`, `source_url`, `source_sha256`, `sessions` containing `session_date`, `week_id`, and `intervals_utc` expressed **(open,close] minute closes**; optional `complete_weeks` mapping week IDs to exact expected session dates. Explicit UTC intervals handle DST, holidays, shortened sessions and pauses; there is no naive UTC-date daily grouping or synthetic missing-minute fill. Complete-day/week output requires every expected minute/session, receipt maxima, and consistent constituent/adjustment. Daily MA200 stays null until200 distinct chronologically ordered complete dates exist. A fixture calendar is never claimed official CME evidence.

Roll manifest: `source_sha256`, `policy_id`, `rolls` with `effective_at_utc`, `from_contract`, `to_contract`, optional `adjustment`. Unexplained constituent changes fail. Adjacent-bar gaps include market movement and **do not prove a same-time roll spread** without overlapping actual contract quotes. Same-expiry NQ/MNQ basis requires exact matching expiry, current receipt, contemporaneous unadjusted prices; it is not curve carry and never approves MNQ order-price mapping. Historical backfill receipt is not historical PIT. Latest back-adjusted history without as-of vintages is not PIT safe. Vendor/calendar manifests passing schema do not independently certify sources. Actual NQ rows in this run:0.

## Fixed CFA8 development study and replay

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m services.trading.bplus.quant.r1.research --archive PRIOR_ARCHIVE --baseline PRIOR_A_STUDY --out NEW_RESEARCH_DIRECTORY
python -m services.trading.bplus.quant.r1.replay --study NEW_RESEARCH_DIRECTORY
python -m services.trading.bplus.quant.r1.comparison --archive PRIOR_ARCHIVE --baseline PRIOR_A_STUDY --study NEW_RESEARCH_DIRECTORY
```

Actual archived MNQ4,301 development rows, same6 WFO blocks/2,325 evaluation timestamps, **old966 and all1,017 excluded rows remain excluded**. Eight fixed causal completed5m features: 15/60m momentum, risk-normalized15/60m momentum, skew20, downside volatility20, abnormal volume20 (prior20-bar mean), observed shock z20 (prior volatility). Existing realized vol20 remains; no duplicate new feature is counted as independent evidence. Gaps/segments reset rolling state; missing warmup/zero denominators stay missing. Prior macro/news eligibility is unchanged. Research is EXPLORATORY_RETROSPECTIVE, not operating PIT.

12 new final bundles +72 outer bundles, unchanged four families, one fixed feature set and two inner parameter candidates per fit; train-only preprocessing and separate calibration reused. Frozen plan precedes fitting/evaluation. No tuning from forward or old final outcomes. Twelve baselines use A's saved TECH models on identical rows. Seven fixed rule comparisons also replay **A's same ensemble rules**, isolating CFA input changes from averaging effects. Same-target equal mean never pools different horizons; 5/15/60 agreement only vetoes a **15m** payoff. Ensemble mean is not separately probability-calibrated. Sign disagreement leaves the15m forecast intact and abstains from the policy; no fake zero-return forecast is substituted.

Feature importance is a **training-median counterfactual replacement** ΔMAE on development WFO, not SHAP, causal attribution or a tradeable feature. Positive error delta suggests usefulness; features not selected are marked unavailable. Regime stability uses observable MA20 sign and fixed0.001 realized-vol threshold, not future outcomes. Cross-horizon/model errors have overlapping targets; correlation is descriptive, not proof of independent alpha. Results include1/2/4x costs, max-fold MDD/CVaR, turnover, same-calendar baselines/NO_TRADE and separate next-open two-confirmation OHLC diagnostics. None is a new blind final test or full real C+/G5 proof.

```bash
python -m pytest -q tests/trading tests/test_axis2_stage1.py
# Separate ProgramGarden environment; no credentials or broker nodes:
python scripts/validate_r1_programgarden.py
```

No user-provided CFA PDF is republished. Hypotheses follow the source-controlled CFA roadmap; this Work did not independently re-read the full PDF. Full NLP, learned gating and RL remain deferred. Positive development results cannot enter the approved registry or activate any broker. All orders remain locked.
