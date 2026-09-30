from datetime import date, datetime, timezone
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.dashboard.common import completed_cutoff, load_config
from src.dashboard.metrics import ratio_series, snapshot, yield_curve
from src.dashboard.model import vintage_value, validate_refresh
from src.operations.regime_pipeline import RegimePipelineError


def frame(dates, values):
    return pd.DataFrame({"date": pd.to_datetime(dates), "value": values})


class DashboardCalculationTests(unittest.TestCase):
    def test_current_et_bar_excluded_even_after_close(self):
        now = datetime(2026, 9, 26, 2, 0, tzinfo=timezone.utc)
        self.assertEqual(completed_cutoff(date(2026, 9, 26), now), date(2026, 9, 24))
        self.assertEqual(completed_cutoff(date(2026, 9, 20), now), date(2026, 9, 20))

    def test_ratio_only_same_date_no_forward_fill(self):
        a = frame(["2026-09-21", "2026-09-23"], [6, 9])
        b = frame(["2026-09-22", "2026-09-23"], [2, 3])
        result = ratio_series(a, b)
        self.assertEqual(result.date.tolist(), [pd.Timestamp("2026-09-23")])
        self.assertEqual(result.value.tolist(), [3])

    def test_ratio_zero_denominator_omitted(self):
        result = ratio_series(frame(["2026-09-23"], [3]), frame(["2026-09-23"], [0]))
        self.assertTrue(result.empty)

    def test_yield_changes_in_bp_and_future_excluded(self):
        result = snapshot(frame(["2026-09-18", "2026-09-24", "2026-09-25", "2026-09-28"], [3.9, 4.0, 4.1, 999]), {"change": "bp"}, date(2026, 9, 25))
        self.assertAlmostEqual(result["daily"], 10)
        self.assertAlmostEqual(result["weekly"], 20)
        self.assertEqual(result["weekly_base"], pd.Timestamp("2026-09-18"))

    def test_missing_comparison_suppresses_change(self):
        result = snapshot(frame(["2026-08-01", "2026-09-25"], [3, 4]), {"change": "percent"}, date(2026, 9, 25))
        self.assertTrue(np.isnan(result["weekly"]))
        self.assertTrue(np.isnan(result["daily"]))

    def test_negative_price_percent_change_not_misleading(self):
        result = snapshot(frame(["2020-04-20", "2020-04-21"], [-37, 10]), {"change": "percent"}, date(2020, 4, 21))
        self.assertTrue(np.isnan(result["daily"]))
        self.assertEqual(result["value"], 10)

    def test_percentile_min_samples_and_direction(self):
        f = frame(pd.bdate_range("2025-10-01", periods=200), range(200))
        result = snapshot(f, {"change": "level", "stress": "low"}, date(2026, 9, 25))
        self.assertEqual(result["percentile_n"], 200)
        self.assertAlmostEqual(result["percentile"], 99.75)
        self.assertAlmostEqual(result["stress_percentile"], 0.25)
        self.assertTrue(np.isnan(snapshot(f.tail(20), {"change": "level"}, date(2026, 9, 25))["percentile"]))

    def test_curve_common_observation_date(self):
        series = {"two": frame(["2026-09-24", "2026-09-25"], [4, 5]), "ten": frame(["2026-09-24"], [3])}
        defs = {"two": {"maturity": 2}, "ten": {"maturity": 10}}
        result = yield_curve(series, defs, date(2026, 9, 25))
        self.assertEqual(set(result.date), {pd.Timestamp("2026-09-24")})
        self.assertEqual(result['금리(%)'].tolist(), [4, 3])

    def test_yoy_does_not_skip_missing_month(self):
        f = pd.DataFrame({"date": ["2024-10-01", "2024-12-01", "2025-10-01", "2025-11-01"],
            "value": [100, 105, 110, 120], "realtime_start": ["2025-12-01"] * 4, "realtime_end": ["9999-12-31"] * 4})
        val, _, _ = vintage_value(f, {"symbol": "TEST", "frequency": "M", "transform": "yoy", "periods": 12}, pd.Timestamp("2025-12-02"))
        self.assertTrue(np.isnan(val))

    def test_future_revision_never_used(self):
        f = pd.DataFrame({"date": ["2026-08-01", "2026-08-01"], "value": [4, 99],
            "realtime_start": ["2026-09-05", "2026-10-01"], "realtime_end": ["2026-09-30", "9999-12-31"]})
        val, _, available = vintage_value(f, {"symbol": "TEST", "frequency": "M"}, pd.Timestamp("2026-09-25"))
        self.assertEqual(val, 4)
        self.assertLessEqual(available, pd.Timestamp("2026-09-25"))

    def test_unknown_or_empty_input_status_blocks_model(self):
        empty = pd.DataFrame(columns=["series_id", "status", "as_of"])
        with self.assertRaises(RegimePipelineError):
            validate_refresh(load_config(), empty, empty, date(2026, 9, 25))

    def test_missing_one_model_status_cannot_be_silent(self):
        c = load_config()
        ids = [k for k, v in c['sources'].items() if v.get('model')]
        status = pd.DataFrame({'series_id': ids[:-1], 'status': 'ok', 'as_of': '2026-09-25'})
        with self.assertRaises(RegimePipelineError):
            validate_refresh(c, status, pd.DataFrame(), date(2026, 9, 25))


class DashboardApplicationTests(unittest.TestCase):
    def test_pages_and_detail_render_offline(self):
        from streamlit.testing.v1 import AppTest
        with patch('src.operations.market_inputs._request_bytes', side_effect=AssertionError('UI must not request data')):
            app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'dashboard/app.py'), default_timeout=30).run()
            self.assertFalse(app.exception)
            labels = {button.label for button in app.sidebar.button}
            self.assertTrue({'데이터 갱신', '이벤트·임시 기록', '주간 공식 기록'} <= labels)
            self.assertFalse(any(widget.label == '새 레짐 기록 유형' for widget in app.sidebar.selectbox))
            for page in ['금리·커브', '환율', '매크로', '레짐', '데이터 상태', '종합']:
                app.sidebar.radio[0].set_value(page).run()
                self.assertFalse(app.exception, [e.message for e in app.exception])
            next(b for b in app.button if b.label == '설명·차트 열기').click().run()
            self.assertFalse(app.exception, [e.message for e in app.exception])


if __name__ == '__main__':
    unittest.main()
