# Work15 2026-10-19 closeout tracker — fixed scope

**Owner:** Google Cloud VM `mnq-ai-forward`. **Branch:** `work15-programgarden-model-inference-20261018`.
**Safety:** research/SHADOW only; no live/demo orders; no alterations to Work13/14 frozen models, existing model manifests, ledger or historic SQLite archive; leave running systemd services unchanged. Fail closed on unknown clocks, futures roll, unsupported news or missing PIT provenance.

**Progress accounting:** Gates are worth 1 point each; never count untested GitHub changes as completed. Publish `n/6` after each VM-verified gate. Status may be DONE, IN_PROGRESS, BLOCKED, PENDING. No unplanned infrastructure or re-training work.

| Gate | Fixed outcome | Evidence required | As of 2026-10-19 12:04 KST verified VM logs |
|---|---|---|---|
| 1 | Existing environment, keys and safety checks | 15/15 tests; FRED reachable; FRED/EODHD configured; execution disabled | DONE |
| 2 | Explain and fix ALFRED/MARKET ImportErrors; classify BLS HTTPError status | Parquet engine READY; 17/17 tests; ALFRED and MARKET FETCHED; BLS 403 classified | DONE |
| 3 | Collect 11 macro + 4 daily-market sources and supported first-seen news | VM snapshot file consistency PASS: ALFRED 11/11, MARKET 4/4, 35 Fed first-seen receipts; BLS HTTP 403 explicitly excluded | DONE_WITH_RSS_EXCEPTION |
| 4 | Causal point-in-time join with historical MNQ feature frame | VM read-only audit PASS for conservative date-floor method; 97,775 vintages; 0 verified macro intraday receipts; 0 news receipts before archived decision; clock/roll and source-universe mismatch | BLOCKED_EXTERNAL_ATTESTATION |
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

## 2026-10-19 12:04 KST — confirmed gate-4 audit, no refetch

Actual VM run at commit `aaa0450`: 1/1 new causal audit tests PASS; `GATE4_CAUSAL_BOUNDARIES_AUDITED_NOT_ATTESTED` and `gate4_passed=false`. Existing immutable snapshot is `snapshot-41wws_0m`; 97,775 ALFRED vintage rows examined. All 11 series have date-floor research candidates, but **ZERO original intraday macro receipts** have been established. Of 35 official Fed RSS first-seen receipts, **ZERO** precede the price archive's assumed decision `2026-10-16T21:00:00+00:00`; 35 occurred afterward. Do not backdate.

Frozen-model catalog: 360 case definitions; **85 Work14 base estimators** examined under hash pinning, `safe_vintage_` column-prefix occurrences 1,864 across inspected estimators (occurrences, not unique columns or cases). Model files untouched. Schema inventory is **not** a runnable multi-source Work13/14 frame. Frozen FinancialJuice/Webull historical news, broker chart clock and active roll validation are still missing.

**Progress stays 3/6 (50%)**. Gate 4 has completed diagnostics but not passed the required PIT provenance acceptance criterion, so Gates 5 and 6 do not become DONE. The safe nonblocking next observation is a read-only check of the already-running *price-only* SHADOW report/service health. It may prove the existing P path runs, but **does not** advance Gate 5's multi-source acceptance criterion. Actual multi-source inference must wait for authentic source receipts and model-compatible features.

### Exact external conditions to unblock multi-source work
1. Record release/collection receipts for **future** FRED/ALFRED announcements on the VM, with source provenance and UTC receive timestamps; retrospective ALFRED vintages do not prove intraday collection.
2. Obtain a lawful, schema-compatible feed for FinancialJuice/Webull news or explicitly re-scope to a new model after separate approval. Public Fed RSS does not reproduce the historical news feature universe; BLS 403 is not to be bypassed.
3. Independently attest MNQ broker time labels, actual completed bars, active contract/roll and 15-minute decision boundaries. Preserve the immutable staging archive.

No re-training, no order execution, no service changes, no re-fetch of the historical snapshot in this closeout.

## Parallel pre-warmup work (fixed scope; no refetch)

A new read-only `scripts/work15_remaining_gates_audit.py` gathers current systemd service states and the already published SHADOW report without restarting any services. It independently checks that the token-protected loopback read-only route is *implemented in source*; this does NOT prove that the running service has `--serve-loopback`, that port 8771 is listening, or that ProgramGarden is connected.

A test-only checker cannot resolve the three external stage-4 prerequisites: authentic intraday macro receive timestamps, equivalent FinancialJuice/Webull news coverage, and LS/CME chart clock plus current MNQ contract roll verification. Inference on the combined inputs remains blocked. Stage count remains **3/6** until actual runtime acceptance criteria pass. Existing price-only Work14 SHADOW remains automatic while awaiting the full 35 continuous 15-minute bars.

One-time VM-only check (no refresh, no retrain):
```bash
cd ~/CME-Financial-Market-Analysis &&
git pull --ff-only origin work15-programgarden-model-inference-20261018 &&
.venv-work15/bin/python -m unittest tests.test_work15_remaining_gates_audit -v &&
.venv-work15/bin/python -m scripts.work15_remaining_gates_audit
```

## 2026-10-19 — ProgramGarden research-only proof via server-side logs

The isolated 8771 GET handler logs `WORK15_RESEARCH_HTTP status=... route=summary safe_report=true|false` to its own systemd journal. No credentials, headers, JSON response bodies or client IPs logged. Existing 8765 and the active price-only SHADOW remain unchanged. Exact third-party client identity cannot be proven from these entries alone; a 200 entry occurring immediately after a manually triggered **research-only** workflow is evidence of an authorized request but not a substitute for ProgramGarden's own execution history.

First deploy the already committed code and restart ONLY the new read-only service:
```bash
cd ~/CME-Financial-Market-Analysis &&
git pull --ff-only origin work15-programgarden-model-inference-20261018 &&
.venv-work15/bin/python -m unittest tests.test_work15_readonly_api -v &&
sudo systemctl restart work15-research-readonly.service &&
sudo systemctl is-active work15-research-readonly.service &&
date -u +'%Y-%m-%dT%H:%M:%SZ'
```

Then manually execute only saved `Work15 Research Monitor` (never the trading workflow) once. After it finishes, read:
```bash
sudo journalctl -u work15-research-readonly.service --since '5 minutes ago' --no-pager -o short-iso | grep WORK15_RESEARCH_HTTP
```

The desired result is `status=200 route=summary safe_report=true`. A 200 confirms the backend served authenticated JSON; it does not prove the frontend transformation/display without its own execution output. If there is no 200, check the request node's credential, HTTP outcome and whether ProgramGarden actually ran. Do not echo secrets or repeat provider fetches.

## Final pre-warmup batch — overseas futures broker readiness

2026-10-19: Official LS OpenAPI catalog provides overseas futures `CIDBT00100` new, `CIDBT00900` amend, `CIDBT01000` cancel, account TR `CIDBQ01800` order list, `CIDBQ02400` order/fill detail, `CIDBQ01500` positions, `CIDBQ03000` balances, and realtime `TC1/TC2/TC3` order notifications; see `https://openapi.ls-sec.co.kr/apiservice`. **This is documentation of transport availability, not evidence that a particular demo account is entitled.** Do not confuse stock/domestic futures sandbox examples with overseas MNQ.

Source-level inspection: `services/trading/bplus/broker.py` inherits a local FakeBroker, `services/trading/bplus/work15/fake_broker.py` has no external transport, and `services/trading/bplus/work15/service.py` has no order/account endpoint. The isolated `work15-research-readonly.service` is GET-only. The existing `ls_mnq_probe.py` only requests OAuth + read-only `o3101`, so no demo order permission is attested. Research risk and clock hypothesis modules are not live-broker evidence.

Run once on VM:
```bash
cd ~/CME-Financial-Market-Analysis &&
git pull --ff-only origin work15-programgarden-model-inference-20261018 &&
.venv-work15/bin/python -m unittest tests.test_work15_broker_readiness_audit -v &&
.venv-work15/bin/python -m scripts.work15_broker_readiness_audit
```
One-shot snapshot of status and mandatory missing evidence; **no HTTP calls, no broker account/order access or model fitting**. Existing SHADOW remains active.

Do NOT enable even DEMO transport before independent account-specific permission verification, actual contract/roll and clock attestation, order submission/idempotency/reconcile/kill-switch contract tests, and research signal safety acceptance. Frozen multiprovider model still cannot be used as execution input. Existing six gate progress remains 3/6 until observed signoffs.
