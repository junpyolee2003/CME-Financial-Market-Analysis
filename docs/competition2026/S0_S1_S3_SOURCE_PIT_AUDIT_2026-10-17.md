# Axis 1+2 source/PIT triage — S0, S1, S3 (2026-10-17)

**Status:** read-only repository evidence audit plus code hardening; **not an external-provider certification.** Scope is pre-ProgramGarden S0/S1/S3 dependencies for S2/S4/S5. No credentials/account API/broker or model releases were invoked. Team Gold source repository has been inspected previously, but **no actual live NewsItem export** is included in verified project receipts.

## What the repo verifies, not what we wish it verified

| Domain | Verified evidence / frozen receipts | Required external proof before Stage 100% |
|---|---|---|
| S0 genuine NQ continuous | `docs/competition2026/r1_sources.json`: `verified_nq_minute_rows=0`, Yahoo `NQ_F` 6,565 daily auxiliary rows excluded; `services/trading/bplus/quant/features.py` checks `NQ_CONTINUOUS` and segment boundaries but a self-reported instrument name is not licensed-source attestation | Licensed/authorized actual NQ constituent contract and minute history, exact session/roll/adjustment and first receipt/PIT; contract-identity/roll/volume/audit QA, comparisons with MNQ |
| S0 macro | `services/runtime/reduced_macro.py` is descriptive current FRED fallback, not archived intraday PIT. BLS archived historical CPI table allows a publication-time+60s **research buffer**, not measured receipt. | Actual publisher/collector first-receipt and revision/vintage audit per macro event; verified consensus prior to release; measured coverage and staleness |
| S1 MNQ bars | `stage1_abc/stage1_decision.json` 31,809 actual 1m, 6,356 complete 5m, 2,116 complete 15m; 18 archived BLS event rows / 2 PIT research features; `verification.json` tests 17 output hashes, 0 observed feature availability/split/segment violations. `stage1` remains `BLOCKED`. | Broker LS local timestamp/end-label official definition, special hours/no-trade session calendar, actual first receipt and roll map; source identity/row QC. Existing conditional dataset must not be silently upgraded. |
| S3 news | `gold_news_upstream_provenance.json`: read-only Gold source pinned `63db5c5`, `live_connection_verified=false`; `r1_sources.json` actual real news records = **0**. `services/trading/bplus/news_bridge/gold.py` rejects unsupported sources, missing/uncertain history; scores editorial not probability | Authorized read-only export with per-message body licensing, `publishedAt/receivedAt/classifiedAt/storedAt/correctedAt`, stable IDs/revision history/origin mode, actual raw body/sha and as-of; numeric expert-reviewed NLP/extraction metrics, event shock/reversal label timestamps |

**Global:** genuine new forward received rows=0; independent final OOS=0, approved models/strategies=0. S5 cannot be promoted by reusing previously exposed 966 rows or R1 development replay 2325 events, changing a hash/filename, or by a user-written `first_received` claim. `execution_permitted=false`.

## Actual code defects corrected in separate PR #4

1. `services/axis2_stage1/pit.py` previously compared only a float at `(feature_id, observed_period, available_at)`. Two different `vintage_id/evidence_sha256/published_at/source_id` records with equal numeric value could silently survive the conflict check. The revised path requires one identical evidence signature; provenance conflict fails closed. Regression tests cover altered vintage/evidence with same numeric value, and allow byte-identical retransmissions.
2. `services/trading/bplus/w3/shadow.py` formerly embedded full arbitrary upstream `inputs` in a status receipt. Future data clients might include private headers, tokens or story body text. The new gate only emits bounded allowlisted source lineage, rejects unknown nested fields and keeps `NO_TRADE`. Existing W3 frozen replay/root-cause receipts are not rewritten.
3. `services/trading/bplus/quant/s5_evidence.py` now binds pre-exposed sample IDs to a policy hash; `scripts/s5_preregister.py` creates an exclusive no-trade hash-pinned freeze of model, feature, risk, strategy, evaluation protocol and exposure list. This is not a notarization or provider feed proof.

## Next engineering tasks in correct order

- **A0 — authorized inputs:** obtain official LS bar-time/session rule in text; confirm actual NQ historical-minute/roll access and Gold live NewsItem export access with authorized owners. No tool may create/guess missing rows, credentials, prices or source receipts.
- **A1 — quarantine/report-only adapters:** implement bounded preflight using actual source bytes with SHA, exact first-receipt provenance, strict `available_at <= decision_time`, source/contract role, completed bar/roll/segment. Quarantine ambiguous rather than forward-fill or substitute.
- **A2 — macro/news:** separate observed actual news receipt from recovered/simulated backfill; validate headline/body correction and numeric extracted facts using curated held-out annotations. No sentiment-as-market-probability inference.
- **A3 — integrated read-only shadow:** feed only qualified inputs to model/selector/independent RiskGate; compare historical frozen outputs without altering original files. Never transport orders.
- **A4 — external S5 evidence:** hash-preregister evaluation plan before new observations, independently attest real source/receipt and exposure index, accumulate *new* forward data over time; only then evaluate costs/alpha. G-INT3 remains BLOCKED even if all software tests pass.

## Status dashboard and next checkpoint

Before new external-source receipts: full Stage percentages **S0=70 S1=80 S2=85 S3=20 S4=80 S5=5 S6=45**, weighted 59.5%; beta pre-PG 26/26 completed (a different denominator). No change to percentages on docs edits or synthetic green CI alone. Evidence-based stage improvement requires new observed data coverage, independently certified source or new full development acceptance and explicit signed revision of weights.

**Branch:** `axis-s0-s5-evidence-hardening-20261017`; Draft PR #4. Existing `competition-mnq-2026` and Draft PR #3 are unchanged.
