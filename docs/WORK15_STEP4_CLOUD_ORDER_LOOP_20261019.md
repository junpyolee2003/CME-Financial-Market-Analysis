# Work15 Step 4 — Cloud owner integration, implementation status

The single-owner Cloud-side boundary was added at
`services/trading/bplus/work15/cloud_order_loop.py`.

## Implemented code
- Accepts only current ProgramGarden control lease/generation, checking immediately before crossing the broker boundary.
- Converts fresh, provenance-attested frozen SHADOW inference into a deterministic one-contract candidate using existing Work15 step 1 bridge.
- Delegates to existing SDK adapter only when a separate broker-attested `BrokerExecutionInputs` and short-lived signed `LiveAdmission` are supplied.
- Retains durable journal semantics: one remote transmission attempt, no retransmission after uncertainty, restart kill latch.
- Stop/expiry/generation mismatch blocks **new entries**. It does not kill active requests or claim protective exits work.

## Not implemented / do not report live
- Continuous broker-observation provider turning actual verified positions/orders/fills/cash/clock/quotes into signed order proof.
- Runtime worker subscription from Work15 frozen inference output into `Work15CloudOrderLoop`.
- Safe protective stop/exit manager for already-open orders/positions, broker TC reconciliation and confirmed restart recovery.
- Authentic ProgramGarden Stop button event and actual 45-second expiry observation.
- Demonstrated LS DEMO order, broker acknowledgment, fill, exit, and transaction-level audit.

All of these remain requirements before claims of working fully automatic DEMO trading.
Never set admission flags true merely to pass tests or use a fake SDK block as live evidence.

## Single acceptance batch
`bash scripts/work15_step4_integrated_acceptance.sh`
Runs only offline code and previously existing tests; does not hit LS API or restart Cloud services. The code batch is not equivalent to runtime sign-off.

## Operational policy
Keep the previous ProgramGarden v3 original research nodes and existing LS OAuth/session untouched. Existing approved strategies count remains zero in the frozen inference service; this does not grant trade authority. Do not use ProgramGarden start / bearer token alone as order authority.
