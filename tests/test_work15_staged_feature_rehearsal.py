"""Read-only history feature rehearsal never certifies or promotes bars."""
import tempfile
import unittest
from pathlib import Path
from scripts.work15_staged_feature_rehearsal import rehearse

class StagedFeatureRehearsalTests(unittest.TestCase):
    def test_missing_history_denies_execution(self):
        with tempfile.TemporaryDirectory() as root:
            r=rehearse(Path(root)/'no-history.sqlite')
            self.assertEqual(r['reason'],'STAGING_NOT_FOUND')
            self.assertFalse(r['history_certified'])
            self.assertFalse(r['execution_permitted'])
            self.assertFalse(r['model_input_admitted'])
if __name__=='__main__':unittest.main()
