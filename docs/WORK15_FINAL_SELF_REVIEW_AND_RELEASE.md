# Work15 final integrated self-review and deployment handoff

## Repository state / what was actually completed
- ProgramGarden-to-Cloud lease control API and v3 application HTTP flow previously exercised.
- Cloud shadow model loop creates and gates research *order candidates* only; current service never invokes order SDK.
- Single-owner broker execution coordinator and existing LS DEMO adapter order transport are code components; no independently verified live broker-evidence provider or active protective cancel/exit manager is attached to the deployed process.
- Market receiver deliberately refuses to POST uncertified MNQ minute bars to the production observation ledger; research REST pipeline remains `production_ready=false`.
- /v1/operations/status explicitly reports active control, last accepted MNQ bar freshness, and missing broker/exit connections. Stale/order-candidate indicator cleared on blocked inference.
- One SSH validation script combines prior relevant suites, read-only service snapshot, and optional ONE restart of `work15-ai`.

## Honest signoff
**NOT RELEASED FOR AUTONOMOUS DEMO ORDERS.**
The code does not create verified evidence or place an LS order. Work15 is not complete for live DEMO trading until actual provider timestamp/roll-attested market bars, complete broker positions/orders/fills/account/clock attestations, protective management (including cancel and exit) and independent end-to-end paper fill/restart recovery are installed and demonstrated. Do not convert unverified read-only account query codes or fake confirmations into authority.

## One final operator run (after GitHub changes)
```bash
cd ~/CME-Financial-Market-Analysis &&
git pull --ff-only origin work15-programgarden-model-inference-20261018 &&
WORK15_APPLY_AI_RESTART=1 bash scripts/work15_step4_integrated_acceptance.sh
```
This is safe code deploy/check, NOT end-to-end order release. It does not request LS OAuth or broker orders. If failing, preserve entire output for diagnosis. No new owner service should be installed until broker/protection manager architecture is finished.

## Dependency contract for actual final implementation
1. Broker control owner: exactly one session/process and single durable command journal; no duplicate LS SDK auth in PG workflow.
2. Market feed: independent completed MNQ 1-minute bar certification and provider clock/roll proof; only then write validated `/v1/observations` under the existing secured endpoint; no backdating.
3. Broker evidence: identity, full paging, order/fill/position equality, verified equity and trade date, current quote and LIMIT price, separate signed paper authorization. Preserve 1-contract cap/6% soft DD/0.25 tick.
4. Protection: independent manager continuing through PG STOP; enforce order reconciliation, stops/targets, expiry and safe close, restart recovery.
5. Prove one user-authorized LS DEMO order from signal to broker ACK/TC3 fill/protective exit/flat reconciliation, without automatic unknown retry; only then classify operational result PASS.

Final gate remains 3/6 until these actual observations are gathered. Self-review of source and tests does not create real broker attestation.
