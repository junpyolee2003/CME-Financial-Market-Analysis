# 2026-10-17 LOCAL LS NQ market-data observation (user terminal)

## Newly verified in VS Code (not in previous Work's cloud environment)
The user ran authenticated **read-only** probes from the existing local CME project with its **already configured demo** LS OpenAPI credentials. Keys and tokens were never copied to GitHub or chat.

1. `python -c "from services.trading.ls_auth_probe import read_demo_credentials; k,s=read_demo_credentials('.env'); print(bool(k),bool(s))"` -> **True True** (presence only, not auth).
2. `python -m services.trading.ls_mnq_quote_probe` -> **ok true**, `MNQZ26` quote `29389.75`, provider exchange `CME`, provider date 20261016, time 160000 (screenshots supplied in chat; snapshot not certified realtime).
3. `python scripts/capture_ls_marketdata.py --symbol NQZ26 --out "...json"` -> **status SNAPSHOT_ONLY**, `NQZ26` price `29391.25`, HTTP200, OAuth+quote 2 requests, 0 account requests, received 2026-10-17T12:34:45.345195+00:00, provider date 20261016, time 155959 (screenshot only, snapshot not continuous/realtime).
4. `python scripts/probe_ls_nq_chart.py --count 30 --out "data/runtime/competition2026/nq_o3103_<timestamp>.json"` -> **HISTORICAL_NQ_PAGE_RECEIVED** from NQZ26 **o3103 read-only**, `bar_count=30`, first provider-local `20261016153100`, last `20261016160000`, `provider_timediff_uninterpreted="-14"`, `more_pages_indicated=true`, HTTP200, 2 external requests, 0 account requests, 0 orders, `response_received_at_utc=2026-10-17T12:46:27.531311+00:00`. The reported `response_sha256` was computed by the script from the API response, but no local bytes were independently transferred to Work by this observation.

**Status update:** Previous Work's `MISSING_DEMO_MARKETDATA_CREDENTIALS` and no-NQ-market-access blockers **do not apply to the user's VS Code environment**. Both NQ and MNQ individual 2026 December futures contracts have proven read-only quote access, and **NQZ26 30 historical 1-minute chart rows** returned. These are actual LS API observations, not fixtures. The **original 17/25 acceptance file is still unchanged**, pending Work's independent examination of sanitized local artifacts and formal gate reevaluation.

**Not proven:** all-history/full-page export, genuine front-month continuous contract, exchange's official UTC basis or start/end bar labeling, special sessions/roll policy, historic bar first receipt at the original past minute, current realtime data, macro first receipt, S5 independent OOS, account/orders, Gold news, durable host. `-14` must not be silently interpreted as authoritative timezone; records are exchange-local labels pending LS specification. OAuth receipt observed 10/17 is not 10/16 historical first receipt.

## Next Work obligations
- Retrieve **only** these existing local artifacts through an authorized local Work Desktop / workspace context. Never search/upload `.env` or paste credentials. If Work's cloud computer cannot see local files, explicitly identify that boundary and provide a single-command sanitized receipt/export; do not revert to "LS lacks NQ."
- Extend existing bounded read-only o3103 code to stage **separately** NQZ26 (not MNQ-only contract guard), with provider symbol checks and immutable first-seen/revision storage, proper pagination/rate limits. Keep MNQ original untouched. Validate quote-vs-chart consistency and NQ↔MNQ expiry roles.
- Investigate official LS `o3103` data dictionary, `timediff=-14`, timezone, 16:00 boundary and CME real session schedule. Preserve hypotheses as unverified until attested.
- Recompute 25 gate statuses based on evidence, **not** goal pressure. Protected branches/Gold stay unchanged; no orders/accounts.
