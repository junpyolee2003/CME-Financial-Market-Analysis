# MNQ Competition Trading — Phase 1 (2026-10-15)

**Safety status: NOT CONNECTED, NO LIVE/SIM BROKER ORDERS, NOT READY FOR UNATTENDED TRADING.**

This is an isolated, broker-independent foundation for the four-day competition build. It **does not** send orders or change the existing Part 6/7 frozen research, `NASDAQ100` branch, or Next.js dashboard.

## Confirmed boundaries

- The existing Binance `QQQUSDT` quote is a **proxy**, never MNQ; it cannot pass `evaluate_entry`.
- Use an exact MNQ contract code (verified against the LS simulation account). Do not guess month/symbol mapping.
- Treat every chart bar as already completed, UTC timezone-aware, and derived from an actual entitled CME contract feed. Test fixtures may be synthetic; execution prices must not.
- The order-intent ledger is not a broker state; account positions, fills, cancellation and buying power must be reconciled from the broker *before* connecting an execution adapter.
- **No broker credentials** go in Git. Never reuse live account credentials in competition code.

## Phase 1 contents

- `core.py`: deterministic 5m breakout + *completed* 15m EMA20/60 filter, ATR14, plus fail-closed entry gate (freshness, real CME quote, position reconciliation, stop, max-risk sizing, daily P&L).
- `ledger.py`: SQLite unique `signal_id` reservation and unresolved order state. No automatic resubmission after restart or timeout.
- `tests/trading`: synthetic fixtures for research only; invariants and recovery tests.

## Required gates before any unattended execution

1. Competition organizer explicitly permits standalone Python bots (or requires a ProgramGarden adapter); confirm allowed host/run infrastructure.
2. Test **actual** LS overseas futures demo quote, exact MNQ contract lookup, historical bars, and OVC/TC1/TC2/TC3 subscription; record quote timestamp and source identity.
3. Confirm whether the demo API supports `CIDBT00100` and which **demo REST endpoint** applies; no real-money endpoint fallback.
4. Add simulation-only authenticated broker adapter: order response checking, broker-side protection orders, cancel/replace, account position/working order/filled event reconciliation, margin and trading-hours checks.
5. Replay historical MNQ bars with exact symbol roll rules, slippage, $1/side commissions (verify official rules), conservative stop-first collisions, walk-forward and out-of-sample testing.
6. Prove restart safety, websocket reconnect, stale data fail-close, duplicate events, broker timeouts, partial fills, gap-through-stop, daily circuit-breaker, and UTC/KST/CME schedule rollovers.
7. Explicit human sign-off to enable simulation orders. **Real-money mode must remain unsupported.**

## Test

`python -m pytest -q tests/trading` from the repository root (requires pytest).

## Critical limits

The `evaluate_entry` function approves a *candidate* only. It is not a final trading authorization: broker-side margin, tick rounding, session hours, verified stop execution and recovery state must still be checked. Never treat a successful offline unit test as proof of a safe unattended trading system.

## LS demo OAuth check without terminal paste

The VS Code PowerShell terminal may not accept paste into Python `getpass`.
The read-only probe now reads **only** `LS_DEMO_APP_KEY` and `LS_DEMO_APP_SECRET`
from the ignored repository-root `.env` (process environment overrides file).
Do **not** reuse `LS_APP_KEY` / `LS_FUTURES_APP_KEY` because they may be live-account keys.

Add to local `.env` (never commit or screenshot actual values):

```dotenv
LS_DEMO_APP_KEY=your_demo_key
LS_DEMO_APP_SECRET=your_demo_secret
```

Run: `python -m services.trading.ls_auth_probe`.
An `ok: true` response confirms **OAuth only**, not simulated CME market-data access or order permission.

## Next gate: read-only MNQ contract-master probe

After the demo-only OAuth check succeeds, from the repository root:

`python -m services.trading.ls_mnq_probe`

This sends **one** `o3101` overseas futures master request to the official
`/overseas-futureoption/market-data` endpoint with only demo credentials.
It never sends a broker order or accesses an account. Expected result fields:
`ok`, `master_records`, `mnq_symbols`, and `mnq_listed_in_master`.

- `ok=true` with no MNQ: master is reachable, but CME/MNQ is not listed.
  Confirm the competition's **special CME demo access** with the organizers.
- `ok=false`: check returned stage, HTTP or broker error code.
- MNQ symbol listed: **not** proof of MNQ quote permission, demo account eligibility
  or trade permission. Independently verify each before attempting any order.

This probe does not print API keys, bearer tokens, account information, or raw
broker response. Do not add keys to issue comments or screenshots.


## Current quote snapshot gate (read-only)

`python -m services.trading.ls_mnq_quote_probe`

Uses only local demo API credentials and sends **one** `o3105` current-price/instrument-info request for `MNQZ26`.
Output is restricted to exact contract identity, last trade price, exchange and broker
trade time; never prints token, account, full broker response or secrets.

An `ok: true` snapshot does **not** confirm quote is current, that the feed is
real-time, that the demo account is mapped, that the market is open, or that
automated orders will be accepted. Next gate is entitlement/timestamp checks
and `OVC` websocket receive with broker account-state reconciliation.


## DEMO OVC websocket 25-second read-only probe

Run after local demo OAuth and MNQZ26 snapshot both succeed:

`python -m services.trading.ls_mnq_ws_probe`

- Sends only `OVC` subscription to **demo** URL
  `wss://openapi.ls-sec.co.kr:29443/websocket`.
  Never accesses the production 9443 WebSocket, and never requests account/order endpoints.
- Captures a bounded maximum of 500 frames for 25 seconds; emits only
  sanitized, matching MNQZ26 trade samples including broker Korea time and
  observed receive-time age. No raw stream messages, tokens, or keys are printed.
- `quote_stream_observed=true` only means at least one valid OVC frame
  was received. Freshness and production readiness remain unverified.
- A successful o3105 REST quote does not imply that OVC ticks can be
  subscribed on a separate demo WebSocket. Error/empty output may represent
  entitlement, network/firewall, exchange off-hours, or subscription rejection.
- Do not enable trading because of these probe results. Account reconciliation
  and controlled demo order acceptance are still missing.

This diagnostic is for finite, local network testing and contains no
automatic-reconnect loop.

## Demo WebSocket diagnostics when zero frames arrive

Run these commands individually in VS Code PowerShell:

```powershell
Test-NetConnection openapi.ls-sec.co.kr -Port 29443
Test-NetConnection openapi.ls-sec.co.kr -Port 8080
python -m services.trading.ls_mnq_ws_probe
```

The first command tests demo WebSocket TCP reachability only. A successful
TCP check does not prove TLS, WebSocket upgrade or OVC subscription approval.
The second is a control check for the previously working OAuth/REST port.
The WebSocket probe returns sanitized failure_stage/failure_code fields
without logging credentials, URLs containing credentials, or response bodies.
If TCP is blocked, check local/network firewall and the official support
channel before trying any alternative endpoint. Never switch to the production
9443 endpoint with demo credentials, and never route orders through an unverified feed.


## Batch LS demo diagnostics — ONE command after updating

Run this once, in the repository root, after `git fetch origin` and
`git merge --ff-only origin/competition-mnq-2026`:

`python -m services.trading.ls_bulk_diagnostic`

**Read-only** requests: one demo-key OAuth token, MNQZ26 `o3103`
minute chart, `CIDBQ03000` account-money response, and
`CIDBQ01500` open-position response. Independently checks demo
port 29443 TCP → verified TLS → unauthenticated WebSocket HTTP Upgrade
(without even sending a subscription). No production WS, no order API,
no account numbers/balances or full broker data in the printed report.

This is a **diagnostic** only. It must never gate trading; recognized
`o3103` bar data may be delayed or incomplete. A broker account
response does not alone prove the simulation account identifier.
A WebSocket HTTP 101 upgrade also does not prove OVC subscription or streaming.

Use one copy-paste line from PowerShell:
`git fetch origin; if ($LASTEXITCODE -eq 0) { git merge --ff-only origin/competition-mnq-2026; if ($LASTEXITCODE -eq 0) { .\.venv\Scripts\python.exe -m pytest -q tests/trading; if ($LASTEXITCODE -eq 0) { .\.venv\Scripts\python.exe -m services.trading.ls_bulk_diagnostic } } }`

The tool categorizes server-side limits separately from local TLS and network
problems. Do not change the hard-coded demo host/port or call any live-order
endpoints as a workaround.

## Official 2026-10-12 TR schema correction

LS Securities distributes official machine-readable TR metadata at:
https://openapi.ls-sec.co.kr/api/apis/public/tr-guides.json?download=true
(version 20261012053652748 at time of inspection).
The current overseas-futures WebSocket path is `/websocket` on *demo* 29443;
the older category-specific path is obsolete in the current guide.

The first account queries were sent with empty input blocks. Their response
codes therefore cannot be considered proof of an entitlement failure.
The current diagnostic supplies required fields:

- CIDBQ03000InBlock1: RecCnt=1, AcntTpCode='1', TrdDt=current Korea date.
- CIDBQ01500InBlock1: RecCnt=1, AcntTpCode='1', QryDt=current Korea date, BalTpCode='1'.

The bulk diagnostic also attempts one bounded authenticated OVC subscription
if demo TLS succeeds. It sends NO ORDERS, prints no raw account data, and
keeps automated execution disabled. Even success is only a preliminary check.
