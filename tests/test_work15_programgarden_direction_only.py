"""Direction-only ProgramGarden API never computes an order candidate."""
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from tests.test_work15_signal_service_regression import service_module, assets


class DirectionOnlyEndpointTests(unittest.TestCase):
    def test_direction_endpoint_not_blocked_by_broker_circuit(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            mod=service_module()
            app=mod.create_app(assets(root,'direction'),root/'work15_direction_only.sqlite','t'*40)
            client=TestClient(app)
            try:
                app.state.ledger.trip('INTERNAL_SERVICE_ERROR')
                response=client.get('/v1/programgarden/direction',
                                    headers={'Authorization':'Bearer '+'t'*40})
                self.assertEqual(response.status_code,200,response.text)
                payload=response.json()
                self.assertEqual(payload['status'],'DIRECTION_UNAVAILABLE')
                self.assertFalse(payload['ready'])
                self.assertIsNone(payload['model_direction'])
                self.assertNotIn('MODEL_RELEASE_OR_CIRCUIT_UNAVAILABLE',
                                 payload.get('blockers',[]))
                self.assertFalse(payload['execution_permitted'])
                self.assertEqual(payload['operational_side'],'HOLD')
                self.assertNotIn('command_id',payload)
            finally:
                client.close()
                app.state.ledger.close()


if __name__=='__main__':
    unittest.main()
