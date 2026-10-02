"""Run a bounded NQ live-provider smoke test and write only transient cache."""

import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.nq.providers.base import ProviderError, atomic_json, load_provider_environment
from src.nq.providers.finnhub_live import FinnhubLiveProvider
from src.nq.providers.yahoo_live import YahooAuxiliaryProvider


def run_finnhub_live(api_key, symbols, duration_seconds, *, provider=None):
    adapter = provider or FinnhubLiveProvider(api_key)
    return adapter.run_smoke_test(symbols, duration_seconds=duration_seconds)


def main() -> int:
    parser = argparse.ArgumentParser(description="Bounded live feed test; Yahoo remains AUXILIARY.")
    parser.add_argument("--provider", choices=("auto", "finnhub", "yahoo"), default="auto")
    parser.add_argument("--symbols", nargs="+", required=True)
    parser.add_argument("--duration-seconds", type=int, default=120)
    args = parser.parse_args()
    load_provider_environment()
    provider_name = args.provider
    if provider_name == "auto":
        provider_name = "finnhub" if os.getenv("FINNHUB_API_KEY") and all(symbol != "NQ=F" for symbol in args.symbols) else "yahoo"
    quotes = []
    status = {"provider": provider_name, "duration_seconds": args.duration_seconds}
    if provider_name == "yahoo":
        provider = YahooAuxiliaryProvider(poll_seconds=60)
        for symbol in args.symbols:
            try:
                quotes.append(provider.poll(symbol))
            except Exception as exc:
                status[symbol] = type(exc).__name__
        status["classification"] = "AUXILIARY"
    else:
        api_key = os.getenv("FINNHUB_API_KEY", "").strip()
        if not api_key:
            status["classification"] = "KEY_MISSING"
        else:
            try:
                result = run_finnhub_live(api_key, args.symbols, args.duration_seconds)
                quotes = list(result["quotes"])
                status.update({key: value for key, value in result.items() if key != "quotes"})
            except ProviderError as exc:
                status["classification"] = "UNKNOWN"
                status["error"] = type(exc).__name__
    cache = ROOT / "data/update_cache/nq/live"
    atomic_json(quotes, cache / "latest_quotes.json")
    atomic_json(status, cache / "provider_status.json")
    print(f"Provider: {provider_name}; classification: {status['classification']}; quotes: {len(quotes)}")
    return 0 if status["classification"] != "KEY_MISSING" else 2


if __name__ == "__main__":
    raise SystemExit(main())
