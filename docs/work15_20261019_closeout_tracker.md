# Work15 2026-10-19 closeout tracker — fixed scope

**Owner:** Google Cloud VM `mnq-ai-forward`. **Branch:** `work15-programgarden-model-inference-20261018`.
**Safety:** research/SHADOW only; no live/demo orders; no alterations to Work13/14 frozen models, existing model manifests, ledger or historic SQLite archive; leave running systemd services unchanged. Fail closed on unknown clocks, futures roll, unsupported news or missing PIT provenance.

**Progress accounting:** Gates are worth 1 point each; never count untested GitHub changes as completed. Publish `n/6` after each VM-verified gate. Status may be DONE, IN_PROGRESS, BLOCKED, PENDING. No unplanned infrastructure or re-training work.

| Gate | Fixed outcome | Evidence required | As of 2026-10-19 11:56 KST verified VM logs |
|---|---|---|---|
| 1 | Existing environment, keys and safety checks | 15/15 tests; FRED reachable; FRED/EODHD configured; execution disabled | DONE |
| 2 | Explain and fix ALFRED/MARKET ImportErrors; classify BLS HTTPError status | Parquet engine READY; 17/17 tests; ALFRED and MARKET FETCHED; BLS 403 classified | DONE |
| 3 | Collect 11 macro + 4 daily-market sources and supported first-seen news | VM reported ALFRED 11/11; MARKET 4/4; Fed 35 headlines; BLS 403; snapshot file consistency audit pending | IN_PROGRESS |
| 4 | Causal point-in-time join with historical MNQ feature frame | Offline conservative vintage/news boundary + frozen feature schema inventory; original macro release/receipt, FJ/Webull and price clock unverified | BLOCKED_IN_PROGRESS |
| 5 | Work13/14 frozen multi-input schema + research-only inference | Model hashes untouched, schema and data matched; don't label OFFICIAL_RSS as FJ/Webull | PENDING |
| 6 | VM report/service health and ProgramGarden research read-only route | Existing services healthy, no orders, authenticated research endpoint only if independently validated | PENDING |

## Verified prior facts
- VM successfully loaded branch through commit `62f9fb6`.
- 17 unittest checks passed. Second isolated live snapshot `snapshot-41wws_0m` at 2026-10-19T02:56:44Z.
- The first ALFRED and MARKET `ImportError` was resolved in VM after installing `pyarrow-26.0.0` in `.venv-work15`; PARQUET_ENGINE_READY and all 15 source series FETCHED.
- FED_PRESS received 20, FED_MONETARY 15 RSS records; BLS_CPI definitively returned HTTP 403 to the VM. Preserve partial state, no bypass/retry loops.
- FRED and EODHD configured on VM; FRED reachable and MOVE EODHD provider returned series status `ok` on latest collection.
- Work15 multi-source model and ProgramGarden production inference NOT ready.

## Stage 2 one-shot verification
Use `scripts/work15_closeout_stage2.sh` after pulling the branch. The runner checks/install only the analysis Parquet requirement in the **existing research venv** when missing, compiles, runs unit tests, performs **one isolated** provider collection, and prints its status. No retry loops or requests to re-run tests after each feed fail.

## Stop conditions
- API auth or access denied: log provider name/status, no bypass or new paid services.
- Clock or release time only assumed: reject as attested PIT for the model.
- RSS articles are only first-seen at collector receipt; they are NOT historical FJ/Webull observations.
- Partial feeds do not silently become complete data.
- If gate 4/5/6 blocked today, record precise reason, do not pretend production readiness.

## Gate 3/4 handoff — no repeated fetch
Already saved snapshot: `data/runtime/competition2026/work15_multisource/snapshot-41wws_0m`.
Use `scripts/work15_snapshot_pit_audit.py --snapshot data/runtime/competition2026/work15_multisource/snapshot-41wws_0m` to verify raw source files and count **only** the news actually first received before the archived MNQ decision. This uses no external API requests. It cannot certify intraday ALFRED release, LS broker clock/roll or feature-equivalent FJ/Webull feeds; gate 4 must stay BLOCKED until these are independently attested.

## Gate 4 current action
Use existing snapshot only. New read-only auditor `scripts/work15_gate4_causal_audit.py` counts ALFRED vintage and original RSS first-seen boundaries and inventories hash-pinned frozen estimator column prefixes. Run it with `--snapshot data/runtime/competition2026/work15_multisource/snapshot-41wws_0m --model-root /home/junpyo_lee2003/MNQ_Work15_Artifacts/assets`. No data collection or inference. Does not authorize gate 5 or new ProgramGarden routing.
