# Work15 multi-provider isolated research refresh (2026-10-19)

## What this collects

- ALFRED: the existing 11-series vintage refresh via FRED, with all underlying vintage rows, an immutable baseline merge and a per-series status.
- Market confirmations: existing DGS20, ZW, SKEW, MOVE collectors in a 90-day vendor window; baseline history stays frozen.
- Official Federal Reserve (press, monetary policy) and BLS CPI RSS: dated headlines, stable source IDs and **first seen receipt time at this run**.

The official RSS feeds are **NOT** equivalent to frozen Work13/14 FinancialJuice/Webull news features. Historical publication dates do not demonstrate when the system first received the story. ALFRED calendar dates and configured 08:30 ET/09:15 ET release notes do not prove actual intraday provider receipt. None of these outputs may be substituted for an attested Work15 production input.

## Preflight

VM `.env` contains FRED_API_KEY and EODHD_API_KEY, mode 0600. No credential is sent to GitHub or printed by the runner. Existing Work15 shadow service and staging archive stay untouched.

## Single one-shot run

```bash
cd ~/CME-Financial-Market-Analysis &&
git pull --ff-only origin work15-programgarden-model-inference-20261018 &&
.venv-work15/bin/python -m py_compile scripts/work15_official_rss.py scripts/work15_multisource_collect.py tests/test_work15_official_rss.py tests/test_work15_multisource_collect.py &&
.venv-work15/bin/python -m unittest tests.test_work15_official_rss tests.test_work15_multisource_collect tests.test_work15_unified_preflight tests.test_work15_provider_discovery tests.test_work15_macro_news_intake tests.test_work15_pit_join_audit -v &&
.venv-work15/bin/python -m scripts.work15_multisource_collect
```

Output is a **new private directory** each run: `data/runtime/competition2026/work15_multisource/snapshot-*/`. It includes `report.json`, `alfred/`, `market_inputs/`, and `official_rss_receipts.jsonl` only when RSS articles were received. All paths are separate from existing `data/update_cache/`, historical archives, models and current `work15_research_shadow.json`.

Exit code 0 means all providers fetched on that run **but NOT** that the multiprovider model is ready; exit code 2 flags a missing/failed provider. Inspect per-series and per-feed statuses in `report.json` before attempting any research join. Expected downstream blockers: intraday macro release/receipt attestation, equivalence of news features, verified price timestamp/roll and schema-compatible Work13/14 multiprovider inference. No live or demo order is permitted.

## Known limitations

ALFRED full-vintage refresh can take time and storage; this is one-shot, not a daemon. Missing optional vendor entitlements, rate limits, official RSS HTTP blocking and publishing holidays can cause PARTIAL_OR_FAILED without introducing fake data. No unrequested paid resources are created. The old frozen model and existing service are never modified by this script.
