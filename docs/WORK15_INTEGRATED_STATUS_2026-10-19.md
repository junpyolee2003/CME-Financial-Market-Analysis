# Work15 integrated status and completion plan
As-of: 2026-10-19. Scope: Github branch `work15-programgarden-model-inference-20261018`, Google VM `mnq-ai-forward` user-provided outputs, ProgramGarden SDK/workflow code and prior HTTP receipt. Not a live Cloud or ProgramGarden UI inspection.

## Immutable reporting contract
- Every subsequent Work15 report MUST contain: last evidence timestamp, GitHub/Cloud/ProgramGarden separate implementation vs live-verification status, six fixed-gate completions, one current blocker, next batch, and changes since last report.
- Fixed legacy gate count: **3/6=50% (gates 1-3 complete; gates 4-6 incomplete)**. This is gate-passage fraction **not** lines-of-code or trading-readiness percentage. Never increase without dated new evidence.
- Execution authorization: **FALSE**; real/demo orders **zero** in all observed probes. Order boundary is non-transmitting and NOT a broker adapter.
- Never edit frozen models/ledger. Never expose keys, cash, order IDs or account numbers in logs.
- Never promote healthy systemd into model inference success or ProgramGarden UI attestation.

## GitHub confirmed by source fetch, 2026-10-19
- `services/trading/bplus/work15/service.py`: FastAPI research inference with frozen model initialization and ledger; no order/account endpoints. Guarded to zero operational quantity.
- `services/trading/bplus/work15/workflow.py`: SDK research-flow guard, validates time, schema, provenance and always outputs HOLD/zero quantity.
- `services/trading/bplus/work15/ls_order_boundary.py`: stub refusing send/amend/cancel with PermissionError; even forged all-true evidence cannot enable transport. Tests included. **NOT an execution adapter**.
- `scripts/work15_broker_readiness_audit.py`: read-only systemd+static-string checks and SHADOW JSON snapshot; booleans for missing live features are conservative defaults, not actual live broker interrogation.
- `scripts/work15_remaining_gates_audit.py`: offline gate 4/5/6 check; explicit unsupported PIT.
- SDK catalog and schemas: CIDBQ01500, CIDBQ03000, CIDBQ01800, CIDBQ02400; actual calls only first two. CIDBT00100/00900/01000 are identified but no transport implemented.
- Tests: 12 passed on VM 2026-10-19 06:18 UTC. These are focused offline unit tests, NOT integration proof.

## Google Cloud observed by user VM output 2026-10-19 06:18 UTC
- Systemd **active**: work15-research-shadow, work15-shadow-receiver, work15-ai, work15-research-readonly.
- Latest audited SHADOW file: `status=BLOCKED`; timestamp absent; `model_inference_executed=false`; `m15_warmup={}`. Prior separate warmup snapshot was 26/35; **not evidence of current 35/35**. Diagnose reporter path/schema/runtime logs in one batch rather than assume model warmed.
- OAuth demo token was observed; o3101 success with 597 symbols including MNQZ26, MNQH27, MNQM27, MNQU27. Listing does not establish correct active tradable roll.
- CIDBQ03000: HTTP200 rsp_cd 00136, 5 rows; SDK explicitly accommodates 00136, but full header+account attestation not completed.
- CIDBQ01500: HTTP200 rsp_cd 00707, 0 rows; absence of holdings NOT established.
- No real/demo order call attempted. No known reliable authoritative order/fill/position reconciliation or cancel/kill verification.
- Prior TLS 401 unauthenticated/200 authenticated and API journal HTTP200 were user-observed, **not** interactive ProgramGarden UI execution evidence.
- Running services do not establish workload freshness, uptime SLA or journal integrity.

## ProgramGarden
- Repo workflow is research-only. Current expected guard: HOLD / operational_quantity 0 / execution_permitted false.
- HTTP receipt supports endpoint integration; interactive ProgramGarden browser UI, workflow graph deployed version, saved node credentials, run history, and end-to-end node execution are NOT independently inspected this session.
- Do NOT claim completed ProgramGarden automation/real trading.

## Fixed six-gate scoreboard
| Gate | Name | State | Required evidence to pass |
|---|---|---|---|
| 1 | Cloud environment and secrets | PASS | Prior VM and secret-handling probes |
| 2 | Dependencies / runtime recoveries | PASS | Prior environment fixes and execution |
| 3 | Macro, market, official news ingestion | PASS_WITH_DOCUMENTED_EXCEPTIONS | ALFRED 11, market DGS20/ZW/SKEW/MOVE and 35 official Fed RSS; BLS 403 and source differences recorded |
| 4 | Point-in-time receipt and broker clock/roll | BLOCKED | Original intraday release receipts, frozen-source news equivalence, provider clock and active contract independently established |
| 5 | Frozen-model feature parity, first live SHADOW inference | BLOCKED | Last-complete 15m bar, 35/35+ bars as required, inference=TRUE with matching feature/model hashes; multi-source PIT separate |
| 6 | Production-equivalent integration | PARTIAL/BLOCKED | Live ProgramGarden workflow evidence, broker entitlement, order/fill/position reconciliation, broker adapter and risk/cancel/kill test |

## Prioritized execution batches (no tiny repetitive SSH loops)
**Batch A: Evidence snapshot + SHADOW unblock + ProgramGarden HTTP status (read-only).**
Capture git commit, four service health and restart loops, latest SHADOW JSON and journal messages with tokens/account data redacted, research endpoint authenticated metadata only and selected model hashes, PG workflow run proof from ProgramGarden UI or exported run history. Clarify stale/wrong-path status before assuming warmup failed.
Acceptance: first frozen price-only SHADOW inference observed with provenance; where blocked, dated cause recorded. No write to frozen assets.

**Batch B: Demo broker read reconciliation and clock/roll (read-only).**
Use SDK-authorized exact contracts, dates and defaults; no guessed request values. Check CIDBQ01500 empty-data semantics via safe local classifier, CIDBQ03000 response header; CIDBQ01800 and CIDBQ02400 orders/fills, pagination, consistent quantity/IDs with masking; verify LS provider clock, market calendar, actual near/next contract and roll.
Acceptance: authoritative position, cash, pending orders and fills attested or documented hard blocker.

**Batch C: Build testable LS simulator adapter, not direct LIVE enablement.**
Build broker transport behind disabled-by-default feature gate. Deterministic dry-run simulator for new/amend/cancel, idempotency/replay, partial fill, cancel race, reconnect/reconcile, risk daily drawdown, position sizing, timeouts, kill-switch, emergency flat, append-only masked journal. Test comprehensive failure scenarios without actual orders. Never write token/order secrets to git.
Acceptance: simulator passes offline integration and code review; `execution_permitted=False` stays.

**Batch D: Approved paper trading handshake and final acceptance.**
After confirmed contest API permission and user explicit approval of an order test, run bounded one-order paper smoke if safe; test acknowledgement, fill and cancel/exit controls; compare broker vs local ledger; ensure PG sends only validated approval signals. No real money and no bypass of gate.
Acceptance: objectively demonstrated workflow end-to-end on approved demo account, fail-closed on all unsafe states.

**Batch E: Multi-source historical fidelity (separate from price-only demo).**
Resolve intraday vintage receipt evidence, source-equivalent FinancialJuice/Webull news, historical price/feature equivalence; do NOT refit frozen models. This is not implied by a successful price-only demo smoke.

## Most urgent issue
At 06:18 UTC four services were active but SHADOW report was BLOCKED with missing observation timestamp. Diagnose this and first inference before any claim the research loop is producing fresh decisions.

## Reporting template
`[asof UTC] | Gate pass 3/6 (50%, unchanged/changed + evidence) | GitHub: ... | Cloud: ... | ProgramGarden: ... | First inference: ... | Broker: ... | Orders: 0 | Blocker: ... | Next batch: ...`

## Progress addendum — 2026-10-19 P2 consolidated batch
- Added `ls_durable_offline_engine.py` independent durable DRY-RUN state with atomic owner-only file, POSIX file locking, SHA256 checkpoint, restart lockout, emergency stop, AccountRisk soft/hard thresholds, loss latch, and no LS SDK/order transport.
- Added integration failure tests and `scripts/work15_p2_integrated_acceptance.sh` single batch runner. GitHub committed; Google Cloud acceptance **not yet executed**, not approved.
- Source-of-truth last VM P2 tests: 20/20 PASS before this batch. New acceptance unverified.
- P0 last confirmed SHADOW 33/35; first inference NOT confirmed. P1 broker inquiry returned 00707 (technical reconciliation blocker only, not revocation of previously user-attested competition entitlement). P3 partial; P4 order transmission blocked; P5 PIT not certified.
- Fixed six-gate scoreboard still **3/6 = 50%**. Distinguish offline P2 implementation from real DEMO broker adapter, still missing.
- One SSH command only after integrated work: `git pull --ff-only ... && bash scripts/work15_p2_integrated_acceptance.sh`.

## Integrated batch update — 2026-10-19 (P0/P1/P2)
- **P2** persist AccountRisk E0, hard/soft latches and stop counters into owner-only atomic simulator checkpoint; old checkpoints without risk evidence fail closed; competing owner detects changed disk checkpoint; duplicate arm disallowed. No external LS transport.
- **P1** broker reconciliation rejects duplicate client order IDs, fill IDs and position-contract rows rather than overwriting silently. Does not promote unverified `00707` to verified no-position.
- **P0** bounded fixed-shape HistoryError code is emitted in future research-cycle reports and read-only diagnostic; does not reveal raw broker messages. Existing running systemd service will continue running old imported code until a separately approved operational restart; **no restart requested in this batch**. Old reports cannot be retroactively classified.
- Consolidated `scripts/work15_p2_integrated_acceptance.sh` now runs P0/P1/P2 tests in one SSH command and reads existing P0 status. Newly added tests await VM verification; do not infer PASS without actual test output.
- SHADOW latest user-observed at 2026-10-19 06:53 UTC: BLOCKED/HistoryError, first inference not verified. Existing source shows earlier 33/35 bars; no evidence of current count.
- Broker order endpoint is still unimplemented, demo orders sent=0, `execution_permitted=False`. Legacy fixed-gate score **3/6=50%**, unchanged.

## Integrated P0 deployment batch — 2026-10-19
- VM acceptance evidence: 46/46 P0/P1/P2 offline tests PASS, at GitHub aed987b. P0 latest report BLOCKED/HistoryError at 07:08 UTC; old process did not yet emit sub-code. P1 read-only query had 00707; previously user-confirmed competition permissions are accepted and not re-litigated.
- Added `scripts/work15_p0_activate_diagnostics.py` with explicit service allowlist and `--restart-shadow` for a single operator-invoked SHADOW service restart; does not modify assets, archives, ledger or other units. Restarts change running process and may interrupt one read cycle; the subsequent report is not immediately evidence of new cycle.
- `scripts/work15_next_integrated_batch.sh` combines scoped P0 tests, single-service restart attempt, status read and P1/P2 nontransmitting assertion. If sudo -n unavailable or unit command unrecognized, fails closed and reports blocker; no privilege changes. GitHub changes unverified on VM until next output.
- P0 root HistoryError subtype and actual successful first model inference remain unknown pending a new post-restart 15-minute cycle. P2 remains an offline engine, not an actual LS order transport. Fixed gate 3/6 = 50%.

## P1/P2 integration batch — 2026-10-19
- P0 PRICE SHADOW first inference now user-verified at 2026-10-19T07:23:45Z: 37/35 continuous M15, 35/35 compatible cases, `model_inference_executed=true`, research-only. Broader gate 5 PIT not satisfied.
- New `ls_demo_integration_boundary.py`: validated unique research intent draft, conflicts cause kill latch; joins already-existing metadata preflight and authoritative snapshot reconciliation; all send/amend/cancel unconditionally rejected, no LS SDK included. Test file and `scripts/work15_p1_p2_integrated_acceptance.sh` added.
- Acceptance not yet run on Google Cloud for this batch. Do not report as completed until VM results. Broker query codes 00707 remain a P1 reconciliation issue, not a claim that contest API permission is absent.
- Actual CIDBT00100/00900/01000 SDK order transport **not yet implemented**; real demo order flow remains unverified. ProgramGarden deployed run UI and P5 multisource PIT still pending.
- Fixed six-gate count unchanged **3/6=50%**; code and research inference progress are reported separately.

## P1/P2 LS paper adapter contract batch (2026-10-19)
- User-attested MNQ contest auto trading permission ACCEPTED. No re-query of entitlement. Actual account reads and reconciliation remain technically unverified.
- Added offline SDK inventory of CIDBT00100 (NEW), CIDBT00900 (AMEND), CIDBT01000 (CANCEL). Field names and requiredness printed, no orders; namespace may be absent and must report unavailable without guessed payloads.
- Added explicit LS paper transport interface and tests: stage/inspect only, mutating new/amend/cancel methods raise TransportBlocked unconditionally; a completion of this batch does NOT constitute actual LS adapter implementation.
- Added one acceptance script `scripts/work15_p1_p2_broker_adapter_batch.sh`; new tests awaiting VM result. Never claim test PASS without user output.
- P0 first price SHADOW inference 37/35, cases 35/35; P1 authoritative snapshots missing; P2 offline guard and durable simulator working based on prior results, transport missing; P3 ProgramGarden UI unverified; P4 no order; P5 PIT pending. Legacy 3/6=50%.

## P1/P2 SDK wire and TC event integration batch — 2026-10-19
- Last verified VM output (prior batch): 18/18 PASS; SDK CIDBT00100, CIDBT00900, CIDBT01000 models present; zero order calls. P0 first price SHADOW inference verified (37/35), not full PIT.
- NEW `ls_demo_wire_and_events.py` uses explicit caller-supplied fields to construct only SDK InBlock1 models; missing/extra/empty fields and invalid MNQ/date/qty are blocked. It does NOT know all official enum and tick rules, create a session, invoke req_async, or send orders.
- NEW offline TC1/TC2/TC3 event projection accepts only explicitly attested normalized events with broker order ID mapping, fill dedup, replay collision lockout. It is NOT a raw LS websocket parser or subscription.
- NEW 10 focused tests plus `scripts/work15_p1_p2_wire_event_acceptance.sh` single VM batch. GitHub code committed; new acceptance result not yet observed. Previously verified P2 durable safety remains intact.
- Next remaining P1/P2 *real* blockers: exact LS enum and price/date semantics and raw TC event wire schema; authoritative broker account/order/fill snapshots and positions; streaming reconnect reconciliation; production-quality LS DEMO order transport, protective exit & cancel behavior. All remain blocked; never infer them from the simulator.
- P3 ProgramGarden actual deployed UI/run history not attested, P4 gated; P5 multi-source PIT pending. Fixed six-gate count 3/6=50%, execution_permitted false.

## P1/P2 order command outcome state — 2026-10-19
- Latest reported Google Cloud acceptance: 28/28 OFFLINE PASS for wire and normalized TC event blocks. No actual SDK order dispatch, broker reconciliation, or real TC streaming.
- New `ls_demo_command_coordinator.py` and tests: mock-executor-only order command state; record UNKNOWN *before* fake call, never automatically retry timeout/unknown outcome, distinguish fake acknowledgment from fill, conflicting idempotency ID latches stop, complete read snapshot never enables trading. This is NOT a DEMO order executor or durable transactional outbox.
- New one-shot test script `scripts/work15_command_coordinator_acceptance.sh` awaits Google Cloud run. Do not describe new tests as passed until VM output.
- P0 first shadow inference observed, P1 authoritative broker reconciliation still missing, P2 actual SDK submission/cancel/amend and raw TC stream still missing, P3 deployed ProgramGarden UI unverified, P4 trading blocked, P5 PIT incomplete. Fixed 3/6=50%, orders sent 0.

## Integrated broker SDK / TC / reconcile / crash recovery code batch — 2026-10-19
- P0 first research inference remains evidenced in VM logs: 37/35 bars and 35/35 cases; not full PIT certification.
- P1/P2 NEW `ls_broker_command_journal.py`: private SQLite WAL FULL sync, unknown-outcome state persisted before any external dispatch, replay not permitted, event dedup and collision fail-close. This is separate from frozen research ledger; no migration of existing broker balances.
- P1/P2 NEW `ls_demo_sdk_adapter.py`: SDK order request builders via official `session.overseas_futureoption().order().CIDBT...`, NEW/AMEND/CANCEL API methods with UNCONDITIONAL dispatch rejection, TC1/TC2/TC3 read-only WebSocket callback registration via official paper SDK interface (requires already-authenticated paper session). Wire and callback runtime NOT validated by Google Cloud or real event receipt.
- P1/P2 NEW `ls_demo_broker_reconciliation.py`: existing account/order/fill metadata preflight plus verified snapshot equality and unknown pending command lockout; does not elevate unverified 00707 or synthetic snapshots to account authority.
- NEW `tests/test_work15_p1_p2_integrated_broker.py`, `scripts/work15_p1_p2_broker_integration_acceptance.sh`: integration smoke, crash restart unknown state, SDK fake wiring, TC no-session lockout, and reconciliation safety. NO Google Cloud test result yet for new batch.
- LIMITATION: Real CIDBT00100/00900/01000 external order sending remains disabled, real TC messages remain unreceived, genuine broker identity/positions/outstanding/fills reconciliation not verified, restart unknown outcomes cannot be resolved without authoritative real reads. This batch is connected implementation scaffolding not completed paper trading.
- P3 deployed ProgramGarden UI unverified; P4 trading gated; P5 full PIT not complete. Fixed six-gate score 3/6=50%; no real or demo orders sent by this work.

## P1/P2 completion push: actual DEMO readonly observation (2026-10-19)
- New `scripts/work15_p1_p2_live_readonly_probe.py` performs ONE authenticated paper SDK session, readonly CIDBQ01800/CIDBQ02400 queries and concurrent TC1/TC2/TC3 websocket subscription (bounded 25 sec). No order-TR invocation. Sanitized metadata ONLY. No account/order/user identifiers or raw messages printed.
- Corrected `ls_demo_sdk_adapter.py` TC event dedup: event identity includes order state / timing / fill rather than collapsing all TC1/TC2 frames with one order number.
- Added one synthetic mocked SDK integration test and `scripts/work15_p1_p2_live_observation_batch.sh` as single acceptance command. GitHub committed, CLOUD NOT YET RUN.
- Actual P1 positions/cash authoritative broker snapshot verification, full-pagination/cross-day reconciliation, raw real TC frame reception, automatic unknown-order lookup, confirmed broker order send/amend/cancel, and kill-switch exit actions remain unverified/unimplemented. No fake claim of 100% P1/P2.
- Historical `00707` remains just a technical account-read issue, not a dispute over user-confirmed contest eligibility. Orders remain disabled. Fixed overall gates 3/6=50%.

## P1/P2 all-four completion push — 2026-10-19
- Previous Google Cloud *observed* P1/P2 result: 8/8 pass, real DEMO CIDBQ01800/02400 HTTP 200 00707 classified as SDK no-data, TC1/2/3 observation success but 0 messages, broker state not attested and orders 0.
- New unified batch: `ls_full_paper_observation.py` and `scripts/work15_p1_p2_full_live_readonly.py`: same DEMO session readonly positions CIDBQ01500, cash CIDBQ03000, outstanding CIDBQ01800, fills CIDBQ02400, plus TC1/2/3; reports persisted command journal uncertain state after restart. Test `tests/test_work15_full_paper_observation.py`; runner `scripts/work15_p1_p2_four_gate_batch.sh`.
- New code committed to GitHub, no VM acceptance yet. The read-only summary does NOT certify authoritative identity, completeness, pagination or agreement of raw broker and local rows. A successful broker response must not be conflated with authoritative reconciliation.
- Real TC event proof requires actual nonzero valid incoming events, not idle socket; real order NEW/AMEND/CANCEL execution requires broker/position/clock/risk/kill-switch attestation and explicit activation decision; it remains intentionally disabled. Unknown remote orders remain blocked and not automatically replayed.
- P0 first research price inference verified; P1 full authoritative reconciliation missing; P2 paper order transport execution and real TC handling unverified; P3 ProgramGarden workflow pending; P4 no order; P5 PIT pending. Global gates remain 3/6=50%, not P1/P2 100%.

## Four-gate TC mock failure correction (2026-10-19)
- VM screenshot for commit eb4a115: single new test FAILED because fake TC callback uses dynamic __getattr__, but ls_demo_sdk_adapter.py explicitly invoked __getattribute__, bypassing the fallback. Bash set -e prevented any real four-TR account/TC observation. No LS order sent.
- Corrected SDK TC callback registration to use getattr for proper dynamic attribute resolution; corrected full account contract regex and enhanced assertion diagnostic. GitHub patch committed; NOT YET RETESTED ON VM. Do not claim real TC or full reconciliation complete from this correction.
- Fixed gate score remains 3/6=50%; P0 confirmed first inference, P1 real authoritative reconciliation pending, P2 real TC event and order transport pending, P3 workflow pending, P4 order blocked, P5 PIT pending.

## P1 private broker evidence analysis integrated — 2026-10-19
- User VM confirmed previous four-TR demo read bundle and TC observation (1/1 test PASS), position 00707 0, balance 00136 5, orders and fills 00707 0, all SDK broker-specific attestation false, TC 0, orders sent 0.
- New module `ls_p1_private_authority.py` consumes four raw responses in memory only and reports redacted TR row counts, account identity agreement, duplicate/missing row identifiers, failure diagnostics, and unresolved journal state without disclosing account data. Integrated with `ls_full_paper_observation.gather` and added two regression tests to the existing one-shot batch. Code committed; VM acceptance not yet run.
- P1 remains incomplete until provenance, pagination, proper SDK no-data semantics, and local/real broker ledger equality can be evidenced. P2 remains incomplete until genuine TC event and order transport are validated, and unknown orders can be resolved from authoritative broker reads. No order dispatch enabled. P0 first SHADOW inference confirmed; P3, P4, P5 pending. Legacy six-gate count 3/6=50%.
