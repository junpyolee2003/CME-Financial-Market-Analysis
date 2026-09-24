"""Validate CPI consensus input and build a raw surprise table when available."""

from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.analysis.event_study import build_surprise_table


INPUT_PATH = PROJECT_ROOT / "analysis" / "inputs" / "cpi_consensus.csv"
OUTPUT_PATH = PROJECT_ROOT / "analysis" / "results" / "cpi_surprises.csv"


def main() -> int:
    frame = pd.read_csv(INPUT_PATH)
    if frame.empty:
        print("BLOCKED: no historical CPI consensus observations are available.")
        print("No CPI surprise or event-reaction result was created.")
        return 0

    result = build_surprise_table(frame)
    result.to_csv(OUTPUT_PATH, index=False, encoding="utf-8-sig")
    print(f"CPI surprise rows: {len(result)}")
    print(f"Saved: {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
