# NQ Part 0 Data Infrastructure

## Architecture and scope

The NQ project is an isolated downstream consumer of the repository's frozen Macro Regime and generic collection infrastructure. `src/nq/` owns NQ-specific catalog, as-of, contract, and quality behavior. It does not alter `src/regime/`, `src/operations/`, `src/dashboard/`, frozen snapshots, or the Macro Regime baseline.

Part 0 produces operational evidence about data availability and integrity. It never produces an investment signal.

## Branch strategy

NQ work is developed on `NASDAQ100`, based on the latest `main` available when Part 0 began. It is not committed directly to `main`.

## Directory separation

- `data/raw/nq/`: source-native or minimally changed NQ-specific inputs.
- `data/processed/nq/`: deterministic cleaned or reconstructed research data. Part 0 creates the directory but does not build an authoritative continuous series without individual contracts.
- `data/update_cache/nq/runs/<RUN_ID>/`: immutable operational runs, ignored by Git.
- `analysis/nq/inputs/`: versioned inventory.
- `analysis/nq/status/`: versioned collection status without credentials.
- `analysis/nq/research/`, `results/`, and `snapshots/`: reserved for later governed Parts.

Raw files are not overwritten by processed outputs. Suspicious source observations are flagged, not deleted.

## Source hierarchy

1. Tier 1 — official exchange, government, or index provider.
2. Tier 2 — licensed/reputable professional vendor.
3. Tier 3 — stable public market-data API.
4. Tier 4 — auxiliary proxy.

Lower-tier data never silently replace a missing authoritative source. `config/nq_sources_v1.yaml` records provider, symbol, role, frequency, source tier, freshness threshold, permissions, and limitations.

## Current availability

Reused without duplicate downloads:

- Yahoo `NQ=F` continuous auxiliary history;
- CFTC NQ Legacy and TFF histories with release dates;
- frozen Macro Regime labels;
- the central FRED/ALFRED macro, Treasury, real-yield, breakeven, financial-conditions, VIX, SKEW, MOVE, FX, cross-asset, and CFTC catalog.

Official Part 0 acquisition supports:

- official Cboe VXN daily history redistributed by FRED (the direct Cboe CDN was blocked in this runtime);
- FRED WALCL, WTREGEN, RRPONTSYD, and WRBWFRBL liquidity components.

Important unresolved requirements:

- authoritative individual NQ contract OHLC/settlement/volume/open-interest/expiration history — licensed CME/authorized vendor required;
- point-in-time NDX earnings, valuation, sales growth, and revisions — licensed/official history required;
- historical NDX constituents and weights — licensed/official point-in-time membership required;
- survivorship-safe breadth — external series or calculation from point-in-time membership;
- Fed Funds/SOFR futures implied policy path — exchange/licensed curve required;
- mega-cap and semiconductor histories — sources cataloged but not pulled merely to fill Part 0.

## NQ futures and continuation

`src/nq/contracts.py` requires source-supplied expiration dates and fields for date, contract, OHLC, settlement, volume, and open interest. It supports deterministic `volume_roll`, `open_interest_roll`, and `fixed_days_before_expiry` selection plus `unadjusted`, `difference_adjusted`, and `ratio_adjusted` outputs.

Every output retains the active contract, roll flag, roll-from/to, raw close, continuous close, roll gap, and methods. `market_return` uses the selected contract's own prior close so a contract-switch price gap is not mislabeled as a market return. No method is declared optimal.

Because authoritative individual contracts are absent, the repository does not yet materialize a production continuous NQ series. Yahoo `NQ=F` remains an auxiliary cross-check only.

## Release-aware and as-of rules

Economic/positioning observations distinguish the observation/reference period from `release_date` or `available_at`. `filter_as_of` rejects records observed or available after the requested date. `backward_asof_join` only joins the latest information available at or before each model timestamp.

The EOD timing rule is Day T completed close → earliest execution Day T+1. No same-close execution is allowed.

## Freshness and quality

Each source has a frequency-appropriate `max_age_business_days` and critical flag. Statuses are `OK`, `STALE`, `MISSING`, `INVALID`, or `BLOCKED`; weekly and monthly sources do not receive daily thresholds.

Checks include missing columns, date parsing, duplicate dates/date-contracts, monotonicity, gaps, numeric values, OHLC constraints, nonnegative volume/open interest, expiration presence, contract ordering, and as-of leakage. Extreme values are retained and flagged for review.

## Immutable runs and reproducibility

Collection creates a new directory with `exist_ok=False` under `data/update_cache/nq/runs/`. It contains:

- `manifest.json`;
- `source_status.csv`;
- `data_freshness.csv`;
- `quality_flags.csv`;
- `config_snapshot/`.

The manifest records requested/effective as-of dates, collection time, Git commit/branch, config hashes, input hashes, source statuses, and runtime versions. Credentials and secret values are never written. Identical source inputs, config, as-of date, and code produce deterministic inventory and processed contract outputs; run identifiers and collection timestamps are operational provenance rather than model inputs.

## CLI

From the repository root:

```bash
python scripts/collect_nq_data.py --as-of YYYY-MM-DD
python scripts/validate_nq_data.py --as-of YYYY-MM-DD
```

The collector refreshes only supported official sources, calculates freshness, writes the inventory, and creates immutable run artifacts. The validator prints explicit availability, critical blockers, freshness, schema, duplicate/gap, and quality status. Neither command emits a market view.

## Known limitations

The repository cannot perform authoritative NQ futures P/L or roll analysis until licensed individual-contract data are provided. FRED current-vintage files are suitable as raw current components; later point-in-time macro studies should reuse ALFRED where revisions matter. Exchange holidays are not encoded in the simple business-day age metric. Current constituents and low-tier price proxies cannot repair point-in-time fundamentals, membership, breadth, or implied-policy history.
