"""Current ALFRED API receipts must never invent historical provider times."""
from datetime import datetime,timezone
from unittest import TestCase
from unittest.mock import patch
import pandas as pd
from scripts.work15_current_alfred_receipts import collect_series
from services.trading.bplus.work15.features import validate_observation


class CurrentAlfredReceiptTests(TestCase):
    def test_current_vintage_observation_uses_actual_receipt(self):
        now=datetime(2026,10,25,3,0,tzinfo=timezone.utc)
        response={'observations':[dict(realtime_start='2026-10-24',
            realtime_end='9999-12-31',date='2026-09-01',value='336.298')]}
        with patch('scripts.work15_current_alfred_receipts._request_json',
                   return_value=response):
            row=collect_series('CPIAUCSL','https://example.invalid/fred',
                               'test-only-key',now)
        self.assertEqual(row['observation_date'],'2026-09-01')
        self.assertFalse(row['original_release_time_verified'])
        self.assertEqual(row['collection_type'],
                         'CURRENT_ASOF_RECEIPT_NOT_FIRST_RELEASE')
        self.assertGreaterEqual(pd.Timestamp(row['available_at']),
                                pd.Timestamp(row['received_at']))
        validate_observation(row,pd.Timestamp(row['received_at']))

    def test_no_matching_realtime_vintage_is_blocked(self):
        now=datetime(2026,10,25,3,0,tzinfo=timezone.utc)
        response={'observations':[dict(realtime_start='2026-10-26',
            realtime_end='9999-12-31',date='2026-09-01',value='1')]}
        with patch('scripts.work15_current_alfred_receipts._request_json',
                   return_value=response):
            with self.assertRaises(ValueError):
                collect_series('CPIAUCSL','https://example.invalid/fred',
                               'test-only-key',now)
