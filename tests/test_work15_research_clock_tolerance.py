"""Research-only one-second clock handling; primary OVC admission stays strict."""
import unittest
from datetime import datetime, timezone
from services.trading.bplus.work15.ovc_primary import research_clock_assessment, dual_clock


def frame(kortm, trdtm):
    return {'header': {'tr_cd': 'OVC'}, 'body': {
        'symbol': 'MNQZ26', 'kordate': '20261025', 'kortm': kortm,
        'ovsdate': '20261025', 'trdtm': trdtm,
    }}


class ResearchClockToleranceTests(unittest.TestCase):
    def test_same_minute_one_second_drift_research_only(self):
        r = research_clock_assessment(frame('220120', '080119'), 'MNQZ26')
        self.assertTrue(r['research_usable'])
        self.assertEqual(r['clock_delta_seconds'], 1)
        self.assertFalse(r['provider_clock_verified'])
        self.assertFalse(r['execution_permitted'])
        with self.assertRaisesRegex(ValueError, 'OVC_EXCHANGE_KOREA_CLOCK_DISAGREEMENT'):
            dual_clock(frame('220120', '080119'), 'MNQZ26',
                       datetime(2026, 10, 25, 13, 1, 21, tzinfo=timezone.utc))

    def test_cross_minute_drift_not_tolerated(self):
        r = research_clock_assessment(frame('220200', '080159'), 'MNQZ26')
        self.assertFalse(r['research_usable'])
        self.assertEqual(r['clock_boundary'], 'MINUTE_BOUNDARY_CROSSED')

    def test_multi_second_drift_not_tolerated(self):
        r = research_clock_assessment(frame('220124', '080119'), 'MNQZ26')
        self.assertFalse(r['research_usable'])

    def test_invalid_contract_not_tolerated(self):
        r = research_clock_assessment(frame('220120', '080119'), 'MNQH27')
        self.assertFalse(r['research_usable'])


if __name__ == '__main__':
    unittest.main()
