# CME 2026-10-17 — Offline beta closeout Work Order (ProgramGarden transfer on 2026-10-18)

> Authoritative project reference: `docs/competition2026/BETA_ENGINE_PLAN_2026-10-17.md`; machine checklist: `docs/competition2026/BETA_READINESS_MATRIX_2026-10-17.json`.
>
> Task: **Complete the pre-ProgramGarden offline integration scope across Axis 1/2/3 by tonight**. Do not represent full S0-S6 (live data, actual news, independent OOS, 24h cloud, external trading) as 100%: their ground-truth base numbers remain S0 70/S1 80/S2 85/S3 20/S4 80/S5 5/S6 45, weighted 59.5%, until actual new evidence exists. Track the `pre_pg` readiness separately with 100% only if every frozen acceptance check for that scope passes.

## Hard safety boundaries

- **No LS real/DEMO account calls, queries, orders, cancellations, amendments, position changes, credentials, Model Release approval, broker credential discovery, cloud provisioning or payments.** No order transport in any runtime. `execution_permitted=false`, approved models/strategies 0, registry unchanged.
- MNQ only, NQ context only. E0 -6% SOFT_PAUSE/-10% HARD_LOCKOUT; protection-first stop/TP, C+, idempotency/UNKNOWN/reconciliation/fencing. No auto-filling gaps or neutral fake macro/news.
- Existing R1/R2/W1/W2/W3 original input snapshots and corrupt artifacts read-only. Use new output directory per run. No performance claim based on exposed WFO. ProgramGarden hosted or Windows GUI import remains not verified; do not claim otherwise.
- Do not merge into production branch or modify team/NASDAQ100 branches without review. Use `beta-offline-20261017-programgarden-handoff` with draft PR #3; advance only fast-forward, no force push.
- No external cloud credit exists. Actual durable WSL `ext4` user evidence exists but Work overlayfs does not count as independent production persistence. G-INT3 remains blocked pending true integrated runtime + final store + 24h and relevant recovery tests. No 24h synthetic claim from finite tests.
- Work credits are limited: work offline with GitHub repo and available R1/W3 vetted inputs; don't repeatedly rebuild unchanged successful subsystems.

## Verified latest code and tests

- Base branch `competition-mnq-2026` at `69854724c4924b6714c0a6b0f2257ebd45f386b5`.
- Draft PR: https://github.com/junpyolee2003/CME-Financial-Market-Analysis/pull/3, previous implementation commits `d7de1fc` (signed short research PnL + plan), `98ba930` (W3 audited ProgramGarden SDK hybrid), `9bff7ac` (strict NO_TRADE decision.schema handoff). Each corresponding GitHub CI on PR branch has passed four jobs; recheck latest head.
- User-run Ubuntu 24.04, ext4, Python3.12.3, SQLite3.45.1: 2 independent new local W3 full 2325 replay successes, 307041 audit records/24 checkpoints on first, 9/9 spawn crash QA, WSL shutdown/restart SHA six files and logical digest PASS. Real forward0, real news0, NQ continuous PIT0, independent OOS0, approved0. 
- Local project source `services/trading/bplus/w3/` currently tested finite replay but W2 `supervisor.py` uses `ManagedRuntime` and container Dockerfile is Python3.11, not compatible with W3 Python3.12 requirement. W2 cloud compose unexecuted. PG SDK W2 existing 72 model parity / 312 feature cells; desktop host connection not validated.

## Mandatory sequence and detailed acceptance

### A. Baseline contract and CI checks
1. Fetch current HEAD of beta PR, read `W3_WORK_HANDOFF.md`, `W3_SQLITE_ROOT_CAUSE_AND_FIX_CLOSEOUT.md`, W2 supervisor, `decision.schema.json`, stage contracts and risk test files. Validate safety invariants before changes.
2. Audit existing implementation; enumerate missing features and observe actual code, never assume a W2/W3 type is interchangeable.
3. Keep exact command, tests, error paths, output and SHA in closeout.

### B. Fix research economics and supersede old exposed development results
1. Confirm corrected LONG/SHORT signed PnL, slip already in fills and commission charged twice; test SHORT profit and adverse stop loss, 1x/2x/4x costs, quantity and drawdown.
2. **Run actual R1 exposed development study in a new output dir** only if verified inputs accessible, inspect signal distributions, 55 old-trades and cost stress. Preserve old receipts unchanged and publish corrected versioned results; if unavailable leave `BLOCKED_R1_INPUT` rather than inventing numbers.
3. Do not change frozen forecast/core replay hashes or promote strategies. Note realized PnL correction can change E0 risk paths and downstream trades.

### C. W2/W3 operational persistence integration
1. Integrate `InstrumentedRuntime` / `AuditedSQLite` into approved **offline-only finite** supervisor path with Python3.12+ and SQLite config fail-closed. Keep existing W2 path untouched or migrate only to a versioned new CLI/new ledger, never alter/migrate an existing ledger in place.
2. Explicit close/periodic checkpoints, WAL checkpoint-on-close disabled, PID+flock owner guard, hash-chain audit+backup. Verify no implicit startup repair, no dangerous auto retry, immutable pins and role. Ensure no unbounded loop or accidental kill overriding protective state.
3. Test same ledger across W3 owner handoff, local RPC STATUS/PROCESS/KILL/SNAPSHOT, duplicate request, stale owner fencing, UNKNOWN intent no retransmit, stop/TP, E0 -6/-10 persisted on restart, and lost file corruption fail-closed.
4. Put W3 container candidate on Python3.12 but **do not claim container execution without actual runtime or durable mount test**; repository CI isolated QA is not cloud deployment. Do not change existing compose to point W3 if incompletely tested.

### D. Research-only autonomous shadow lifecycle and gating
1. Deliver a finite (max finite wall time) offline shadow runner that only reads validated saved model/data inputs. No account, no credential strings, no LS endpoints, no external order module, and no model approvals. Defaults NO_TRADE on missing live NQ/news/PIT/source/contract and sends no intent to any broker.
2. Show deterministic strategy candidates/scores and risk blockers in a local, versioned status receipt including same hash logic. Check that all invalid data returns blocked status, not fake live observations.
3. Support intentional operator stop, no restart-on-corruption, manual recovery only, atomic status file and health observability, signal cleanup. Avoid relying on Work cloud runtime staying alive after task exit. 24h final store validation still separate.

### E. ProgramGarden handoff & exact parity
1. Keep `decision.schema.json`; actual W3 receipt `services.trading.bplus.w3.pg_handoff` must build solely when audit/backup/full replay evidence matches. Use a **fresh new output path** and 40-char repo commit; refuse tampered/old/different ledger; no execution permit.
2. Unit mock tests are not actual R1 end-to-end; run against verified R1 W3 output if available. Confirm `report.replay.source.source_data_hash` actual key, time/freshness/stage blockers, schema validator and NO_TRADE.
3. SDK local HTTPRequestNode hybrid test W3 is **not** ProgramGarden Windows GUI import and hosted network; leave those tasks for Oct18.
4. Produce `PROGRAMGARDEN_HANDOFF_2026-10-18.md` with step-by-step Windows desktop app import, safe localhost topology/WSL2 caveats, private ephemeral capability/secret never committed, SDK workflow and RPC request examples with credentials redacted, explicit no broker access. If cloud host lacks localhost, fail closed and do not tunnel publicly without separate review.

### F. Completion/test thresholds
1. `python -m pytest -q tests/trading tests/test_axis2_stage1.py`, `python -m services.trading.bplus.w3.faults --out NEW_PATH`, `python scripts/validate_w3_hybrid.py`, `python -m pytest -q tests/trading/bplus/test_w3_pg_handoff.py`,  full available relevant R1 W3 replay+audit verification. Full GitHub CI 4/4 jobs success; record commits/runs exact.
2. Mark each of six P0-P5 checklist tracks and each S0-S6 **pre_pg contract** PASS only on actual tests. For full stage progress and validation don't manufacture percentages; retain 59.5 baseline if no reweighted metric signed off.
3. Provide `BETA_ENGINE_CLOSEOUT_2026-10-17.md`, tests and defects, actual research result if possible, GitHub PR branch commit, dashboard percentages for all S0-S6 and per-track checklist `verified/total`, exact G-INT3/4/5 blockers and the Oct18 host-app acceptance sequence.
4. Do not advance to ProgramGarden GUI/LS/real DEMO/cloud without separate explicit user authorization. No silent operating orders on Oct 19.

## User report format — after each meaningful subtask

Show **two progress views**:
- Full Axis/Stage dashboard (S0-S6 percentages 70/80/85/20/80/5/45 baseline plus any evidence-approved updates), weighted overall, and stage validation gate status (not numeric if denominator absent).
- Pre-ProgramGarden checklist for P0-P5 and pre-pg S0-S6 `verified / total` percentage computed from a defined, fixed checklist in `BETA_READINESS_MATRIX_2026-10-17.json`; a complete pre-pg checklist 100% does **not** mean real independent OOS, actual cloud or broker safety 100%.
- For every task, link PR/commit/run and say tests confirmed vs pending. If tasks require user input or unavailable original ZIP files, stop that task and mark `BLOCKED`, proceed with independent safe parts.
