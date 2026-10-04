from datetime import date
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from src.operations.market_inputs import (
    SeriesSpec,
    build_status,
    business_day_age,
    merge_frames,
    normalize_frame,
    stitch_frozen_baseline,
)


def spec() -> SeriesSpec:
    return SeriesSpec(
        series_id="MOVE",
        name="ICE BofA MOVE Index",
        provider="eodhd",
        symbol="MOVE.INDX",
        source_tier="licensed_vendor",
        source_url="https://example.invalid",
        start_date=date(2002, 11, 13),
        date_column="date",
        value_column="close",
        baseline_path=Path("missing.csv"),
        max_age_business_days=2,
        notes="test",
        api_key_env="EODHD_API_KEY",
    )


class MarketInputTests(unittest.TestCase):
    def test_merge_replaces_overlap_and_excludes_future_rows(self) -> None:
        existing = pd.DataFrame(
            {"date": ["2026-09-24", "2026-09-25"], "close": [100.0, 101.0]}
        )
        fresh = pd.DataFrame(
            {"date": ["2026-09-25", "2026-09-28"], "close": [102.0, 103.0]}
        )
        result = merge_frames(
            existing,
            fresh,
            date_column="date",
            as_of=date(2026, 9, 27),
        )
        self.assertEqual(result["date"].tolist(), ["2026-09-24", "2026-09-25"])
        self.assertEqual(result["close"].tolist(), [100.0, 102.0])

    def test_normalization_keeps_provider_identity(self) -> None:
        result = normalize_frame(
            pd.DataFrame(
                {"date": ["2026-09-25"], "close": [96.0], "volume": [0]}
            ),
            spec(),
        )
        self.assertEqual(result.iloc[0]["series_id"], "MOVE")
        self.assertEqual(result.iloc[0]["value"], 96.0)
        self.assertEqual(result.iloc[0]["source_tier"], "licensed_vendor")

    def test_business_day_age_ignores_weekend(self) -> None:
        self.assertEqual(
            business_day_age(date(2026, 9, 25), date(2026, 9, 28)),
            1,
        )

    def test_status_marks_old_observation_stale(self) -> None:
        normalized = normalize_frame(
            pd.DataFrame({"date": ["2026-09-22"], "close": [78.56]}),
            spec(),
        )
        status = build_status(
            normalized,
            spec(),
            as_of=date(2026, 9, 28),
            collected_at="2026-09-28T00:00:00+00:00",
        )
        self.assertEqual(status["status"], "stale")
        self.assertEqual(status["age_business_days"], 4)

    def test_failed_status_keeps_numeric_age_nullable(self) -> None:
        status = build_status(
            pd.DataFrame(),
            spec(),
            as_of=date(2026, 9, 28),
            collected_at="2026-09-28T00:00:00+00:00",
            error="provider unavailable",
        )
        self.assertEqual(status["status"], "failed")
        self.assertIsNone(status["age_business_days"])

    def test_frozen_baseline_wins_overlap_and_provider_extends(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            baseline_path = Path(directory) / "MOVE.csv"
            pd.DataFrame(
                {
                    "date": ["2026-09-21", "2026-09-22"],
                    "value": [81.1974, 78.5609],
                }
            ).to_csv(baseline_path, index=False)
            current = spec()
            current = SeriesSpec(
                **{**current.__dict__, "baseline_path": baseline_path}
            )
            provider = normalize_frame(
                pd.DataFrame(
                    {
                        "date": ["2026-09-22", "2026-09-23"],
                        "close": [78.56, 95.45],
                    }
                ),
                current,
            )
            result, cutover = stitch_frozen_baseline(provider, current)
        self.assertEqual(cutover, "2026-09-22")
        self.assertEqual(result["value"].tolist(), [81.1974, 78.5609, 95.45])
        self.assertEqual(
            result["data_layer"].tolist(),
            ["frozen_baseline", "frozen_baseline", "operational_provider"],
        )


if __name__ == "__main__":
    unittest.main()


def test_yahoo_market_context_keeps_long_daily_history_source_code():
    from pathlib import Path
    source=(Path(__file__).resolve().parents[1]/"services/runtime/market.py").read_text(encoding="utf-8")
    assert '"range": "10y"' in source
    assert '"bars": bars[-3000:]' in source
