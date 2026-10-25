"""Offline regression: real short MNQ bars can generate model inputs without 35x15m/21d.

No synthetic history is persisted, no LS API called, and no order is sent.
The OHLCV rows below are test fixtures only.
"""
import unittest
import numpy as np
import pandas as pd

from services.trading.bplus.work15.features import shadow_frame
from services.trading.bplus.work15.inference import FrozenModels


CASE = dict(work='work14', group='P', task='net',
            effective_variant='minute_only', horizon=240, gate=0.0)


def bars(count, start='2026-10-22T13:00:00Z'):
    base = pd.Timestamp(start)
    rows = []
    for n in range(count):
        at = base + pd.Timedelta(minutes=n)
        price = 24100.0 + (n % 4) * 0.25
        rows.append(dict(
            kind='bar', contract='MNQZ26',
            source='LS_DEMO', actual_contract=True,
            provider_clock_verified=True, roll_verified=True,
            completed=True, start_at=at.isoformat(),
            received_at=(at + pd.Timedelta(minutes=1, seconds=2)).isoformat(),
            open=price, high=price + 0.25,
            low=price - 0.25, close=price, volume=4 + n))
    return rows


class ShortActualHistoryTests(unittest.TestCase):
    def test_five_real_minutes_without_15m_or_21days_is_usable(self):
        obs = bars(5)
        now = pd.Timestamp(obs[-1]['start_at']) + pd.Timedelta(minutes=1, seconds=20)
        frame, blockers = shadow_frame(obs, now, CASE)
        self.assertEqual(blockers, [])
        self.assertEqual(len(frame), 1)
        self.assertEqual(frame.attrs['input_coverage']['completed_15m_bars'], 0)
        self.assertEqual(frame.attrs['input_coverage']['observed_et_dates'], 1)
        self.assertTrue(np.isfinite(float(frame.iloc[0]['close'])))
        self.assertTrue(pd.isna(frame.iloc[0]['m15_atr']))
        for key in ('own_ret1','own_ret5','own_vol20','own_trend20','regime_id'):
            self.assertIn(key, frame.columns)
            self.assertTrue(pd.isna(frame.iloc[0][key]), key)
        self.assertTrue(pd.isna(frame.iloc[0]['atr']))

    def test_short_15m_history_no_long_warmup_blocker(self):
        obs = bars(15)
        now = pd.Timestamp(obs[-1]['start_at']) + pd.Timedelta(minutes=1, seconds=20)
        frame, blockers = shadow_frame(obs, now, CASE)
        self.assertEqual(blockers, [])
        self.assertEqual(frame.attrs['input_coverage']['completed_15m_bars'], 1)
        self.assertLess(frame.attrs['input_coverage']['observed_et_dates'], 21)

    def test_pmn_requires_both_news_and_real_pit_macro(self):
        case = {**CASE, 'group': 'PMN'}
        obs = bars(15)
        now = pd.Timestamp(obs[-1]['start_at']) + pd.Timedelta(minutes=1, seconds=20)
        frame, blockers = shadow_frame(obs, now, case)
        self.assertIsNone(frame)
        self.assertEqual(blockers, ['LIVE_NEWS_COVERAGE_MISSING'])
        at = pd.Timestamp(obs[-1]['start_at'])
        obs.append(dict(kind='news', channel='FinancialJuice',
                        message_id='fixture-pmn-1', revision=0,
                        text='Federal Reserve inflation update',
                        published_at=(at - pd.Timedelta(minutes=1)).isoformat(),
                        received_at=at.isoformat(),
                        available_at=at.isoformat()))
        frame, blockers = shadow_frame(obs, now, case)
        self.assertIsNone(frame)
        self.assertEqual(blockers, ['PIT_MACRO_MISSING:CPIAUCSL'])

    def test_old_available_macro_vintages_remain_usable(self):
        from services.trading.bplus.work15.features import SERIES
        case = {**CASE, 'work': 'work13', 'group': 'PM'}
        obs = bars(15, start='2026-10-22T13:00:00Z')
        now = pd.Timestamp(obs[-1]['start_at']) + pd.Timedelta(minutes=1, seconds=20)
        old = pd.Timestamp('2026-05-01T04:00:00Z')
        for series in SERIES:
            obs.append(dict(kind='macro', source='ALFRED_VINTAGE',
                            series=series, value=100., vintage_verified=True,
                            vintage_date='2026-04-30', observation_date='2026-03-01',
                            revision=0, received_at='2026-04-30T14:00:00Z',
                            available_at=old.isoformat()))
        frame, blockers = shadow_frame(obs, now, case)
        self.assertEqual(blockers, [])
        self.assertEqual(frame.iloc[0]['safe_vintage_CPIAUCSL_v'], 100.)

    def test_future_macro_receipt_not_backfilled(self):
        from services.trading.bplus.work15.features import SERIES
        case = {**CASE, 'work': 'work13', 'group': 'PM'}
        obs = bars(15)
        now = pd.Timestamp(obs[-1]['start_at']) + pd.Timedelta(minutes=1, seconds=20)
        for series in SERIES:
            obs.append(dict(kind='macro', source='ALFRED_VINTAGE',
                            series=series, value=100., vintage_verified=True,
                            vintage_date='2026-10-22', observation_date='2026-09-01',
                            revision=0, received_at='2026-10-22T14:00:00Z',
                            available_at='2026-10-23T04:00:00Z'))
        frame, blockers = shadow_frame(obs, now, case)
        self.assertIsNone(frame)
        self.assertEqual(blockers, ['PIT_MACRO_MISSING:CPIAUCSL'])

    def test_partial_minutes_do_not_invent_complete_candles(self):
        obs = bars(4)
        now = pd.Timestamp(obs[-1]['start_at']) + pd.Timedelta(minutes=1, seconds=20)
        frame, blockers = shadow_frame(obs, now, CASE)
        self.assertIsNone(frame)
        self.assertEqual(blockers, ['NO_COMPLETE_ACTUAL_5M_BAR'])

    def test_stale_market_data_remains_blocked(self):
        obs = bars(10)
        now = pd.Timestamp(obs[-1]['start_at']) + pd.Timedelta(minutes=5)
        frame, blockers = shadow_frame(obs, now, CASE)
        self.assertIsNone(frame)
        self.assertEqual(blockers, ['STALE_MNQ_DATA'])

    def test_missing_atr_does_not_create_fake_protective_levels(self):
        model = FrozenModels.__new__(FrozenModels)
        model.cases = {'test': CASE}
        frame = pd.DataFrame({'atr': [np.nan]})
        signal = model.signal('test', frame, np.array([[0.2, -0.1, 0.6]]))
        self.assertEqual(signal['side'], 'HOLD')
        self.assertIsNone(signal['stop_points'])
        self.assertIsNone(signal['target_points'])
        self.assertFalse(signal['execution_permitted'])


if __name__ == '__main__':
    unittest.main()
