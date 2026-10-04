#!/usr/bin/env python3
"""Probe official future-calendar adapters without exposing credentials."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def load_root_env() -> None:
    """Load the project .env explicitly; values are never printed."""
    path = ROOT / ".env"
    if not path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(path, override=False)
        return
    except ImportError:
        pass
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key and key.replace("_", "").isalnum():
            os.environ.setdefault(key, value.strip().strip('"').strip("'"))


def main() -> int:
    load_root_env()
    try:
        from services.calendar.future import refresh_all
        from services.runtime.store import RuntimeStateStore

        with tempfile.TemporaryDirectory(prefix="cme-calendar-acceptance-") as temp:
            rows = refresh_all(RuntimeStateStore(Path(temp)))
        print(
            "source_id\tstatus\tevents\tnearest\terror_type\tsafe_message"
            "\tuniverse_count\tuniverse_role\tmatched_earnings\tfuture_earnings"
            "\tcoverage_pct\tmissing_tickers\tfinnhub_events\talpha_vantage\tofficial_ir"
            "\tdelivery_mode\tlive_access"
        )
        for row in sorted(rows, key=lambda item: item["source_id"]):
            print(
                "\t".join(
                    ("-" if value is None or value == "" else str(value))
                    .replace("\t", " ")
                    .replace("\n", " ")
                    for value in (
                        row["source_id"],
                        row["status"],
                        row.get("future_event_count", 0),
                        row.get("nearest_verified_future_event"),
                        row.get("error_state"),
                        row.get("safe_error_reason") or row.get("error_message_safe"),
                        row.get("universe_security_count"),
                        row.get("universe_source_role"),
                        row.get("matched_earnings_security_count"),
                        row.get("future_earnings_event_count"),
                        row.get("earnings_universe_coverage_pct"),
                        row.get("missing_earnings_tickers"),
                        row.get("finnhub_event_count"),
                        row.get("alpha_vantage_event_count"),
                        row.get("official_ir_future_event_count"),
                        row.get("schedule_delivery_mode"),
                        row.get("live_access_status"),
                    )
                )
            )
        return 0
    except Exception as exc:  # unexpected script/store/import failure only
        print(f"INTERNAL_FAILURE\t{type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
