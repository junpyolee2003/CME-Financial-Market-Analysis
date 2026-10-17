# 2026-10-17 VS Code LS NQ/MNQ 1-minute pages: real local run

This document transcribes user-provided PowerShell results. These files/credentials are on the user's Windows PC, NOT in GitHub or Work cloud. It does not assert independent raw file examination.

- Existing NQ30 local probe imported: status LOCAL_PROBE_IMPORTED, rows 30, original content data_hash 9d9fe8e537cde158100a8b09f96d0da367704d1f56a0a42d5e6073d477a446bf, no account/order request.
- New LS NQZ26 o3103 multi-page fetch: HISTORICAL_PAGES_STAGED_UNVERIFIED_CLOCK, 20 pages, **3600 rows**, quarantined 0, external_requests 21 (OAuth + 20 charts), account_requests 0, orders 0, data_hash 1241d46946b41e927b0dedc64dd0b08383625322bc1d11e3325d76a44544c280.
- New LS MNQZ26 o3103 fetch: HISTORICAL_PAGES_STAGED_UNVERIFIED_CLOCK, 2 pages, **360 rows**, quarantined 0, external_requests 3, account_requests 0, orders 0, data_hash 3cb13d525b3f5ee6fe4b482a5ad5c45ee00df2f01ea933bd97f2da3a61df3245.
- Actual NQ/MNQ historical alignment: 360 shared provider-local minute labels, 0 masked. Assumed America/Chicago / END; official_clock_verified=false, continuous_chain_verified=false, spread_is_trade_signal=false, execution_permitted=false.
- Original raw-byte SHA256 of latest sanitized NQ JSON (from comparator): e953239c77ddb45fb972345b52b57f3cf4e5d280586b991b02957eb2c24d0f24
- Same for sanitized MNQ JSON: c0721ca93a8331568b62ab3f59de882a667f510b6d93d5f92e7d6b4c0f3531be
- Aligner's canonical alignment_hash: 7e3f5b0e817b426d8a11a9df99619eb8cfc075458e48986a39be1c9b30f5276a.

User ran existing Work2 script with ExistingNqProbe, NqPages20, MnqPages2. New NQ 3600 and MNQ360 are independent local read-only API calls, NOT fixture data. Provider first-receipt at historical minute, official clock and roll, and unseen forward OOS are NOT attested. No secrets or orders were used. Previous Work2 cloud NQ=0 applies only to its cloud runtime and MUST NOT be used to negate user's actual PC collection.

Before updating 17/25 official gate ledger, Work MUST inspect authorized original sanitized NQ/MNQ/alignment JSON files and verify hashes/clock/contract. Do not commit account secrets, project .env, bearer tokens, original SQLite DB, sessions, etc. The user can attach three reviewed sanitized outputs. Current Stage S0 2/5, S1 3/5, S2 5/5, S3 3/5, S4 4/5 pending evidence adjudication.
