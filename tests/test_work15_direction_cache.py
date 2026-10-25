"""Last-valid AI direction persists without changing its historical timestamp."""
import tempfile
import unittest
from pathlib import Path
from services.trading.bplus.work15.direction_cache import load,save

class DirectionCacheTests(unittest.TestCase):
    def test_roundtrip_and_release_fingerprint(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'work15_last_valid_direction.json'
            row=dict(model_direction='SHORT',direction_signal='SHORT',
                     model_time='2026-10-23T20:55:00+00:00',
                     computed_at='2026-10-23T20:56:00+00:00',
                     model_hash='hash-one',contract='MNQZ26',execution_permitted=False)
            save(path,row)
            restored=load(path,model_hash='hash-one',contract='MNQZ26')
            self.assertEqual(restored['model_direction'],'SHORT')
            self.assertEqual(restored['model_time'],row['model_time'])
            self.assertEqual(restored['computed_at'],row['computed_at'])
            self.assertIsNone(load(path,model_hash='hash-two',contract='MNQZ26'))
            self.assertIsNone(load(path,model_hash='hash-one',contract='MNQH27'))
    def test_no_false_direction(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'work15_last_valid_direction.json'
            save(path,dict(model_direction='HOLD',model_time='a',
                           computed_at='b',model_hash='one',contract='MNQZ26'))
            self.assertIsNone(load(path,model_hash='one',contract='MNQZ26'))

if __name__=='__main__':
    unittest.main()
