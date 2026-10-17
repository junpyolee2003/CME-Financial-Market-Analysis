# W1 D1–D18 offline integration runner — 2026-10-17

Only finite Python/file/FakeBroker commands. No account API, protected market-data authentication, actual order node or activation command exists here. `execution_permitted=false`; actual model/strategy approval0. W1 is distinct from future Work2 PG/cloud acceptance.

## Inputs and environments

Use branch competition-mnq-2026 at the final tested commit in W1_D1_D18_TEST_CI_2026-10-17.json. Install `requirements-mnq.txt` and pytest8. R1 ZIP is an immutable input:35,435,467 bytes,227 entries,SHA256 `950474baa0a22c2820aa1afb1daf0240f789e4d45bda90ea5f745a2627e828e1`. User filename suffix `(3)` does not change bytes. No retraining/native pickle deserialization is needed. Original R1 ZIP stays separately available; W1 package does not duplicate it.

```bash
python -m pip install -r requirements-mnq.txt 'pytest>=8,<9'
python -m services.trading.bplus.w1 verify-package --zip /ABS/R1.zip --out /ABS/NEW_R1_INPUTS
python -m services.trading.bplus.w1 audit --package-root /ABS/NEW_R1_INPUTS
python -m services.trading.bplus.w1 replay --study /ABS/NEW_R1_INPUTS/study --archive /ABS/NEW_R1_INPUTS/archive --out /ABS/NEW_REAL_REPLAY
python -m services.trading.bplus.w1 study --study /ABS/NEW_R1_INPUTS/study --archive /ABS/NEW_R1_INPUTS/archive --out /ABS/NEW_WFO_RESEARCH
python -m services.trading.bplus.w1 qa --out /ABS/NEW_SYNTHETIC_QA
python -m services.trading.bplus.w1 status
python -m pytest -q tests/trading tests/test_axis2_stage1.py
```

All output directories must be NEW; never overwrite R1/frozen plans or reuse a QA DB for a real role. `replay --limit N` is a smoke check only, not full acceptance. Full actual replay requires2,325 exact original development WFO timestamps and12 saved outer inferences per timestamp. Repeat into a second directory and compare `core_result_hash` and `forecast_trajectory_hash`. `report_hash` and gzip bytes may differ because measured timing is intentionally separate. Full strategy study compares deterministic plan/report hashes; no fresh independent final OOS is claimed.

## Contracts and path separation

`w1.contracts.v1` wraps existing inner quant/B+ objects: MarketEvent,FeatureSnapshot,ModelForecast,StrategyCandidate,RiskDecision,ExecutionEvent,ForwardOutcome. Explicit UTC, source/version/hash, role and `execution_permitted=false` are mandatory. `RETROSPECTIVE`, `SEALED_FORWARD`, `SYNTHETIC_QA` are pinned in dedicated stores. Single-contract MNQZ26 is never relabelled NQ continuous. No actual NQ bridge,200-day history,news layer or macro PIT certification is fabricated for the real path.

Historical unknown receipt and measured availability remain null in the envelope. Original feature payload/hash, including later archive collection timestamps and declared backfill close-time hypotheses, are preserved exactly. These are explicitly conditional retrospective inputs, not certified historical PIT. Values/publication/observation availability after decision fail. Actual Forward requires original producer signature plus actual R1 Collector measured receipt/source/session/freeze evidence; fixture or weekend replay cannot increase actual counters. Unknown news is missing, not calibrated neutral.

`forecast_set` uses only original outer-fold models at that fold's frozen evaluation timestamps; final bundles are hash-checked but not applied to their training past. No label/return/adverse target is passed into online candidate generation. Model forecasts5/15/60 remain independent. Same-target four-family means reuse the R1 rule. Current B+ v2 monetary utility is a **15m** payoff;5/60 are separately identified context, never pooled or rescaled to15m. Candidate expected end-return utility is not a strategy-conditioned calibrated expected payoff, LCΒ/CVaR/MDD validation or approval. Unknown release metrics remain null and existing selector rejects all actual research candidates.

## Runtime and protection

W1Runtime wraps the existing BPlusEngine and BPlusFakeBroker; externally supplied numeric candidates can only remain RESEARCH. The same selector,confirmation,RiskGate and consumed-signal protections remain authoritative. Actual missing inputs/empty approved registry → FLAT/quantity0/fills0. Synthetic fixture approvals exist only inside separate QA DBs.

`process(event, analysis_factory=...)` commits valid-data hard protection/reconciliation before expensive model callback. Short broker phases use one Runtime lock; a waiting callback holds no lock. A concurrent newer protective tick can close a position and supersede the old analysis; stale results cannot create risk. `enqueue/drain` preserves chronological ordering and prioritizes protection before analytics at equal event time. This is local coordinator engineering, not cloud-hosted multi-host execution. Fresh45sec QA deadlines and stale forecasts are tested; measured local replay CPU percentiles do not certify actual feed-to-decision SLA because historical receipt is unknown.

Single-file SQLite lease/fence/heartbeat/intent identities survive restart. R1 real replay uses an explicit long lease for sparse historical virtual time only; short lease expiry/takeover/stale-owner behavior is tested separately in QA. State is not a distributed consensus lock. Unknown orders block risk, old IDs cannot re-enter, and all exits require full C+ reanalysis/fresh independent setup. E0 -6%/-10%, daily loss,consecutive-stop reduction,immutable hard stop/finalTP and integer quantity checks are preserved.

On SQLite corruption: read-only restart integrity check runs BEFORE owner acquisition, no repair/recreation; processing SQL errors latch owner failure and prevent automatic retry/fill. Retain failed DB for diagnosis, stop this owner, never substitute a new empty live ledger. Storage durability/backup/fault-injection is an explicit Work2 acceptance requirement. See closeout for the actual failed attempt and repeat evidence.

## ProgramGarden interface rehearsal

Install `requirements-programgarden.txt` in a SEPARATE environment. Run all six validators, ending `python scripts/validate_w1_programgarden.py`. W1 adds6 actual offline CodeNode contract cases; combined legacy/B+/numeric/core/R1/W1 =46. These are synthetic mathematical/role-boundary fixtures,0 broker nodes/credentials; full runtime/native model hosting is not certified.

Read-only API: `GET /api/v1/trading/bplus/w1` serves hashed published engineering evidence only and never probes an account. There is no execution toggle. Existing Next/browser checks continue to run; W1 does not modify the user's PG board.
