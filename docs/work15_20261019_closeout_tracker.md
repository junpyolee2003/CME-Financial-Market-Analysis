# Work15 2026-10-19 closeout tracker — fixed scope

**Owner:** Google Cloud VM `mnq-ai-forward`. **Branch:** `work15-programgarden-model-inference-20261018`.
**Safety:** research/SHADOW only; no live/demo orders; no alterations to Work13/14 frozen models, existing model manifests, ledger or historic SQLite archive; leave running systemd services unchanged. Fail closed on unknown clocks, futures roll, unsupported news or missing PIT provenance.

**Progress accounting:** Gates are worth 1 point each; never count untested GitHub changes as completed. Publish `n/6` after each VM-verified gate. Status may be DONE, IN_PROGRESS, BLOCKED, PENDING. No unplanned infrastructure or re-training work.

| Gate | Fixed outcome | Evidence required | As of 2026-10-19 11:46 KST |
|---|---|---|---|
| 1 | Existing environment, keys and safety checks | 15/15 tests; FRED reachable; FRED/EODHD configured; execution disabled | DONE |
| 2 | Explain and fix ALFRED/MARKET ImportErrors; classify BLS HTTPError status | Parquet engine check, safe HTTP status, one fresh collect | IN_PROGRESS |
| 3 | Collect 11 macro + 4 daily-market sources and supported first-seen news | Per-series statuses, provider count, raw snapshots, failed feeds explicitly listed | PENDING |
| 4 | Causal point-in-time join with historical MNQ feature frame | Exact source receipts, no future releases, required macro coverage, correct news schema; otherwise BLOCKED | PENDING |
| 5 | Work13/14 frozen multi-input schema + research-only inference | Model hashes untouched, schema and data matched; don't label OFFICIAL_RSS as FJ/Webull | PENDING |
| 6 | VM report/service health and ProgramGarden research read-only route | Existing services healthy, no orders, authenticated research endpoint only if independently validated | PENDING |

## Verified prior facts
- VM successfully loaded branch through commit `c7d1c62`.
- 15 unittest checks passed. First isolated live provider snapshot `snapshot-cuu0v2gq` at 2026-10-19T02:46:49Z.
- ALFRED and MARKET failed with `ImportError`, no exception details reported. Both existing writers call pandas `.to_parquet()`; repo `requirements-analysis.txt` declares `pyarrow>=15`. An absent parquet engine is a hypothesis, not confirmed on VM.
- FED_PRESS received 20, FED_MONETARY 15 RSS records; BLS_CPI failed HTTPError. Official BLS RSS URL is correct; response HTTP status not previously logged.
- FRED and EODHD configured on VM; FRED reachable in prior diagnostic, EODHD has not yet independently passed a live query.
- Work15 multi-source model and ProgramGarden production inference NOT ready.

## Stage 2 one-shot verification
Use `scripts/work15_closeout_stage2.sh` after pulling the branch. The runner checks/install only the analysis Parquet requirement in the **existing research venv** when missing, compiles, runs unit tests, performs **one isolated** provider collection, and prints its status. No retry loops or requests to re-run tests after each feed fail.

## Stop conditions
- API auth or access denied: log provider name/status, no bypass or new paid services.
- Clock or release time only assumed: reject as attested PIT for the model.
- RSS articles are only first-seen at collector receipt; they are NOT historical FJ/Webull observations.
- Partial feeds do not silently become complete data.
- If gate 4/5/6 blocked today, record precise reason, do not pretend production readiness.
