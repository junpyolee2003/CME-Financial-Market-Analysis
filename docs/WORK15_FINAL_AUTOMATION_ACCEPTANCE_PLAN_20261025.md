# Work15 unattended four-family MNQ → ProgramGarden delivery plan (2026-10-25)

## Definition of done
- LS DEMO MNQ minute observations, Telegram news, and 11 ALFRED series are continuously refreshed or retain the last **causally available, verified** value.
- Every new completed eligible decision candle produces at most one versioned four-family decision (P/PN/PM/PMN) with explicit data-as-of and expiry. Valid inference gives LONG/SHORT; unavailable inference yields no trade.
- The existing ProgramGarden 30-second poll retrieves the latest *eligible* decision. A model vote alone never authorizes a broker order.
- Existing control lease, circuit, model-release pin, order journal, broker evidence and protection gating remain in force. Avoid synthetic observations, fabricated freshness, backdated vintage data, and test orders.

## Stage 1 — Current code-path audit (GitHub review complete; runtime reconciliation pending)
- `four_family_live.py` resolves frozen Work13 2025H2 Linear h240 P, PN, PM, PMN and votes on `predict` outputs; 4-way Golden inference succeeded on VM.
- `features.shadow_frame()` requires a recent completed MNQ bar and 5m decision candle, causal news and macro features for relevant families. Macro's blanket 120-day expiry was removed; individual vintage receipts must be genuinely available at decision time.
- `service.live_four_family_direction()` is **read-only** and blocked when circuit OPEN or model-release not ACTIVE.
- `service.signal_payload()` opts into the four-family *direction advisory* only when `WORK15_FOUR_FAMILY_LIVE=1`. Its broker candidate currently comes from separate `candidate_from_four_family()`; publishing a research direction is NOT proof of ProgramGarden executable signal parity.
- `/v1/programgarden/signal` contains broker/order/lease gates. Do not bypass them.
- The existing auto-shadow loop uses the legacy single-case snapshot/inference path; it is NOT proof of automatic persisted 4-model decisions.
- VM last observed: 2496 MNQ bars through 2026-10-23 20:58 UTC; 1090 news through 2026-10-24; 11 ALFRED receipts available from 2026-10-25 04:00 UTC; circuit `INTERNAL_SERVICE_ERROR / OPEN`. No live four-family inference or ProgramGarden delivery success yet.

## Remaining dependent stages / evidence required
2. LS MNQ receiver: confirm active systemd cadence, actual contract and fresh completed bars when exchange trading; re-connect and backfill genuine receipts safely.
3. Telegram: confirm restart and reconnect behavior, receipt/availability watermark and duplicate handling.
4. ALFRED: schedule idempotent receipt fetch, comparison of newest vintage/observation and ingestion; retain prior verified releases until replaced.
5. Live Work13 feature contract: inspect actual pipeline `feature_names_in_`; compare to causal `shadow_frame` features for each family. Validate metadata and model score semantics.
6. Four-family inference: wire durable, versioned per-candle calculation; separate vote direction from order eligibility, ensure equal timestamps and causal freshness.
7. Signal publication: ensure ProgramGarden's fetched advisory is **the same** four-family result, with decision_at, version, expiry, and duplicate protection. Broker candidate remains guarded and may be HOLD.
8. ProgramGarden project: observe 30-second authenticated polling, parse response and verify model direction + expiry propagated, without placing test orders.
9. Investigate `INTERNAL_SERVICE_ERROR`, model-release status, broker/protection preconditions; recover circuit only by existing evidence-based API after prerequisites pass.
10. Supervision: systemd restart policy, health metrics, alarms, controlled rollouts and market-close handling.
11. End-to-end acceptance: new source receipt → one fresh four-family inference → API response → ProgramGarden receipt, fail-closed on stale/disconnected input, repeated execution without operator/SSH.

## Status convention
A task is DONE only after evidence for its definition-of-done. Code merged, tests passed, VM deployed, runtime live, and actual ProgramGarden receipt are separate statuses. Overall progress denominator: 11 tasks, each equally weighted; partial work is displayed separately and does not count as DONE.
