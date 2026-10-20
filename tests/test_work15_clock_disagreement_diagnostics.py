"""Cross-clock disagreement diagnostics never weaken OVC admission."""
import unittest
from datetime import datetime, timezone
from services.trading.bplus.work15.ovc_primary import dual_clock,clock_disagreement_delta,clock_disagreement_boundary
from services.trading.bplus.minute_diagnostics import MinuteDiagnostics

class ClockDiagnosticTests(unittest.TestCase):
    def test_signed_skew_and_existing_rejection(self):
        frame={'header':{'tr_cd':'OVC'},'body':{
            'symbol':'MNQZ26','kordate':'20261020','kortm':'160001',
            'ovsdate':'20261020','trdtm':'020000'}}
        self.assertEqual(clock_disagreement_delta(frame,'MNQZ26'),1)
        with self.assertRaisesRegex(ValueError,'OVC_EXCHANGE_KOREA_CLOCK_DISAGREEMENT'):
            dual_clock(frame,'MNQZ26',datetime(2026,10,20,7,0,1,tzinfo=timezone.utc))
    def test_clock_boundary_is_diagnostic_only(self):
        def message(kor,us):
            return {'header':{'tr_cd':'OVC'},'body':{
                'symbol':'MNQZ26','kordate':'20261020','kortm':kor,
                'ovsdate':'20261020','trdtm':us}}
        self.assertEqual(clock_disagreement_boundary(message('160001','020000'),'MNQZ26'),'SAME_MINUTE_SKEW')
        self.assertEqual(clock_disagreement_boundary(message('160000','015959'),'MNQZ26'),'MINUTE_BOUNDARY_CROSSED')
        self.assertIsNone(clock_disagreement_delta(message('160000','015959'),'WRONG'))

    def test_no_skew_on_invalid_frame(self):
        self.assertIsNone(clock_disagreement_delta({'header':{'tr_cd':'OVC'},'body':{}},'MNQZ26'))
    def test_blocked_minute_returns_skew_summary_without_admission(self):
        d=MinuteDiagnostics('MNQZ26',strict_clock=True)
        d.connect(datetime(2026,10,20,6,58,tzinfo=timezone.utc))
        d.clock_skew_counts[datetime(2026,10,20,7,0,tzinfo=timezone.utc)]={'1':4}
        d.faults.add(datetime(2026,10,20,7,0,tzinfo=timezone.utc))
        result=d.candidate(datetime(2026,10,20,7,1,tzinfo=timezone.utc),
                           datetime(2026,10,20,7,1,5,tzinfo=timezone.utc))
        self.assertEqual(result['reason'],'STREAM_INCOMPLETE')
        self.assertEqual(result['clock_skew_seconds_counts'],{'1':4})
if __name__=='__main__':unittest.main()
