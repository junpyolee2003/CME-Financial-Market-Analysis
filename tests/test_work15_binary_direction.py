"""Binary frozen-model direction: no broker calls or production writes."""
import unittest
import tempfile
from pathlib import Path
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from services.trading.bplus.work15.ledger import digest
from tests.test_work15_signal_service_regression import service_module, assets, CASE


class BinaryDirectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.choose = staticmethod(service_module().binary_model_direction)

    def test_net_model_compares_actual_long_short_scores(self):
        self.assertEqual(self.choose([[1.1, -0.2, 0.01]], 'net'), 'LONG')
        self.assertEqual(self.choose([[-0.4, 0.2, 0.99]], 'net'), 'SHORT')

    def test_direction_and_meta_use_classifier_probability(self):
        self.assertEqual(self.choose([[0, 0, 0.51]], 'direction'), 'LONG')
        self.assertEqual(self.choose([[0, 0, 0.49]], 'meta'), 'SHORT')

    def test_triple_uses_long_short_class_scores(self):
        self.assertEqual(self.choose([[0, 0, 0, 0, 0.3, 0.6]], 'triple'), 'SHORT')

    def test_tie_is_deterministic_and_never_hold(self):
        self.assertEqual(self.choose([[0., 0., 0.5]], 'net'), 'LONG')
        self.assertEqual(self.choose([[0., 0., 0.5]], 'direction'), 'LONG')

    def test_missing_or_invalid_inference_fails_without_a_direction(self):
        for prediction, task in [(np.array([[np.nan, 0., 0.5]]), 'net'),
                                 ([[1.]], 'net'),
                                 ([], 'net'),
                                 ([[1., 2., 3.]], 'unsupported')]:
            with self.subTest(task=task, prediction=str(prediction)):
                with self.assertRaises(ValueError):
                    self.choose(prediction, task)


class BinaryDirectionHttpTests(unittest.TestCase):
    def test_readonly_binary_direction_survives_legacy_control_stop(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            mod=service_module()
            app=mod.create_app(assets(root,'binary'),root/'work15_binary.sqlite','t'*40)
            client=TestClient(app)
            now=pd.Timestamp.now(tz='UTC').isoformat()
            fingerprint=digest(app.state.models.manifest)
            inferred=dict(
                case_id=CASE,mode='SHADOW',decision_at=now,
                model_direction='SHORT',model_release_id='legacy',
                model_release_hash=fingerprint,execution_permitted=False,
                source=dict(kind='LS_DEMO_SHADOW_RECEIPT',actual_mnq=True,
                            contract='MNQZ26',last_completed_bar_at=now))
            try:
                app.state.ledger.append('infer:binary-fixture','SHADOW',inferred)
                # No /v1/control/start: legacy Work15 lease intentionally inactive.
                response=client.get('/v1/programgarden/signal',
                                    headers={'Authorization':'Bearer '+'t'*40})
                self.assertEqual(response.status_code,200,response.text)
                payload=response.json()
                self.assertEqual(payload['model_direction'],'SHORT')
                self.assertEqual(payload['model_direction_status'],
                                 'RESEARCH_DIRECTION_AVAILABLE')
                self.assertEqual(payload['signal'],'HOLD')
                self.assertFalse(payload['execution_permitted'])
                self.assertFalse(payload['order_authorized'])
            finally:
                client.close()
                app.state.ledger.close()


if __name__ == '__main__':
    unittest.main()
