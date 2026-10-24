"""Exercise the actual FastAPI factory/routes with only frozen-model I/O stubbed.

No archived model checks, LS requests, broker orders or production DB writes.
The stub is scoped to loading a private module name, not the normal service.
"""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from services.trading.bplus.work15.ledger import digest
from services.trading.bplus.work15.model_releases import ModelReleaseRegistry,manifest_hash

CASE='w14_2025H2_linear_P_h240_net_selected'
STAMP=pd.Timestamp.now(tz='UTC').floor('s')


class StubFrozenModels:
    def __init__(self,root):
        self.manifest=json.loads((Path(root)/'manifest.json').read_text())
        self.cases={r['id']:r for r in json.loads((Path(root)/'cases.json').read_text())}
        self.models={'work14/models/fixture/model.joblib':object()}
        self.files={k:{'sha256':'a'*64} for k in self.models}
    def frame_for(self,case,count=1):
        return pd.DataFrame({'price_feature':[1.]},index=pd.DatetimeIndex([STAMP]))
    def predict(self,case,x):return np.zeros((len(x),3))
    def signal(self,case,x,p):
        return dict(side='LONG',stop_points=10.,target_points=20.,horizon_minutes=240)


def service_module():
    stub=types.ModuleType('services.trading.bplus.work15.inference')
    stub.FrozenModels=StubFrozenModels
    path=Path(os.environ.get('WORK15_TEST_SERVICE_SOURCE',
        'services/trading/bplus/work15/service.py'))
    spec=importlib.util.spec_from_file_location('services.trading.bplus.work15._http_regression',path)
    module=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{'services.trading.bplus.work15.inference':stub}):
        spec.loader.exec_module(module)
    return module


def assets(root,name):
    path=Path(root)/name;path.mkdir()
    (path/'manifest.json').write_text(json.dumps({'release':name}))
    (path/'cases.json').write_text(json.dumps([dict(id=CASE,expected=[[0,0,0]],
        work='work14',fold='fixture',group='P',effective_variant='selected')]))
    return path


class SignalServiceRegression(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name);self.assets=assets(self.root,'baseline')
        self.mod=service_module()
        self.env=patch.dict(os.environ,{},clear=False);self.env.start()
        os.environ.pop('WORK15_MODEL_RELEASE_REGISTRY',None)
        self.app=self.mod.create_app(self.assets,self.root/'work15_test.sqlite','t'*40)
        self.client=TestClient(self.app)
        self.headers={'Authorization':'Bearer '+'t'*40}
    def tearDown(self):
        self.client.close();self.app.state.ledger.close();self.env.stop();self.tmp.cleanup()
    def get(self,path):return self.client.get(path,headers=self.headers)
    def start(self):
        r=self.client.post('/v1/control/start',headers=self.headers,json={'workflow_id':'work15-primary'})
        self.assertEqual(r.status_code,200)
    def seed_inference(self,side='LONG',bad_hash=False):
        values={'price_feature':1.};event='fixture-event-id-long-enough'
        fingerprint=digest(self.app.state.models.manifest)
        snapshot=dict(event_id=event,case_id=CASE,at=STAMP.isoformat(),values=values,
            mode='SHADOW',model_release_id='legacy',model_release_hash=fingerprint)
        result=dict(case_id=CASE,decision_at=STAMP.isoformat(),mode='SHADOW',
            source=dict(kind='LS_DEMO_SHADOW_RECEIPT',contract='MNQZ26',actual_mnq=True,
                        last_completed_bar_at=STAMP.isoformat()),
            feature_hash='f'*64 if bad_hash else digest(values),
            model_hashes=[{'sha256':'a'*64}],model_release_id='legacy',
            model_release_hash=fingerprint,execution_permitted=False,
            research_signal=dict(side=side,stop_points=10.,target_points=20.,horizon_minutes=240))
        # Matches the deployed format: snapshots do not have feature_hash.
        self.app.state.ledger.append('snapshot:'+event,'SHADOW',snapshot)
        self.app.state.ledger.append('infer:'+event,'SHADOW',result)
        return event
    def test_four_family_live_route_is_read_only_and_requires_complete_models(self):
        result=self.get('/v1/research/four-family/live')
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['model_direction_status'],'UNAVAILABLE')
        self.assertFalse(result.json()['execution_permitted'])
        self.assertFalse(result.json()['four_family_live_ready'])
        self.assertEqual(self.client.get('/v1/research/four-family/live').status_code,401)

    def test_four_family_opt_in_does_not_fall_back_to_price_only(self):
        self.start()
        self.seed_inference()
        with patch.dict(os.environ,{'WORK15_FOUR_FAMILY_LIVE':'1'}):
            r=self.get('/v1/programgarden/signal')
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['model_direction_status'],'UNAVAILABLE')
        self.assertIsNone(r.json()['model_direction'])
        self.assertFalse(r.json()['order_authorized'])

    def test_inactive_hold_is_200_and_does_not_trip_circuit(self):
        for _ in range(2):
            r=self.get('/v1/programgarden/signal')
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()['signal'],'HOLD')
            self.assertFalse(r.json()['execution_permitted'])
            self.assertIsNone(self.app.state.ledger.circuit())
    def test_active_no_data_hold_is_200(self):
        self.start();r=self.get('/v1/programgarden/signal')
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['reason'],'NO_LIVE_INFERENCE')
        self.assertIsNone(self.app.state.ledger.circuit())
    def test_real_snapshot_format_can_publish_candidate(self):
        self.start();self.seed_inference();r=self.get('/v1/programgarden/signal')
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['signal'],'BUY')
        self.assertEqual(r.json()['quantity'],1)
        self.assertEqual(len(r.json()['command_id']),64)
        self.assertFalse(r.json()['order_authorized'])
        self.assertFalse(r.json()['execution_permitted'])
        self.assertEqual(self.get('/v1/programgarden/signal').json()['command_id'],r.json()['command_id'])
    def test_hash_mismatch_is_hold_without_circuit_mutation(self):
        self.start();self.seed_inference(bad_hash=True);r=self.get('/v1/programgarden/signal')
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['signal'],'HOLD')
        self.assertIsNone(self.app.state.ledger.circuit())
    def test_model_hold_is_200(self):
        self.start();self.seed_inference(side='HOLD');r=self.get('/v1/programgarden/signal')
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['reason'],'MODEL_HOLD')
    def test_unauthenticated_read_still_401(self):
        self.assertEqual(self.client.get('/v1/programgarden/signal').status_code,401)
    def test_snapshot_infer_signal_roundtrip(self):
        self.start()
        frame=self.app.state.models.frame_for(CASE)
        frame.attrs.update(contract='MNQZ26',last_completed_bar_at=STAMP.isoformat())
        with patch.object(self.mod,'shadow_frame',return_value=(frame,[])):
            snap=self.get('/v1/snapshot')
        self.assertEqual(snap.status_code,200,snap.text)
        inferred=self.client.post('/v1/infer',headers=self.headers,
            json={'event_id':snap.json()['event_id'],'execution_permitted':False})
        self.assertEqual(inferred.json()['status'],'INFERRED',inferred.text)
        signal=self.get('/v1/programgarden/signal')
        self.assertEqual(signal.status_code,200,signal.text)
        self.assertEqual(signal.json()['signal'],'BUY')
        self.assertFalse(signal.json()['order_authorized'])
    def test_existing_circuit_is_not_cleared(self):
        self.app.state.ledger.trip('EXISTING_FAILURE')
        r=self.get('/v1/programgarden/signal')
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['signal'],'HOLD')
        self.assertEqual(self.app.state.ledger.circuit()['reason'],'EXISTING_FAILURE')
    def test_shared_market_evidence_path(self):
        with patch('services.trading.bplus.work15.market_evidence_status.report',return_value={'status':'fixture'}) as report:
            self.assertEqual(self.get('/v1/programgarden/diagnostics').status_code,200)
            report.assert_called_once_with(contract='MNQZ26')


class ModelHotSwapRegression(unittest.TestCase):
    def test_swap_and_rollback_without_pg_or_broker_restart(self):
        with tempfile.TemporaryDirectory() as root:
            a=assets(root,'A');b=assets(root,'B')
            registry_path=Path(root)/'work15_releases.sqlite'
            registry=ModelReleaseRegistry(registry_path)
            for label,path in [('A',a),('B',b)]:
                registry.register(release_id=label,assets=path,expected_manifest_sha256=manifest_hash(path),
                    case_id=CASE,source_commit='a'*40)
            registry.activate('A',expected_current=None)
            mod=service_module()
            with patch.dict(os.environ,{'WORK15_MODEL_RELEASE_REGISTRY':str(registry_path)}):
                app=mod.create_app(a,Path(root)/'work15_hot.sqlite','t'*40)
            frame=app.state.models.frame_for(CASE)
            frame.attrs.update(contract='MNQZ26',last_completed_bar_at=STAMP.isoformat())
            client=TestClient(app);headers={'Authorization':'Bearer '+'t'*40}
            with patch.object(mod,'shadow_frame',return_value=(frame,[])):
                first=client.get('/v1/snapshot',headers=headers).json()
                registry.activate('B',expected_current='A')
                second=client.get('/v1/snapshot',headers=headers).json()
                self.assertNotEqual(first['event_id'],second['event_id'])
                stale=client.post('/v1/infer',headers=headers,json={'event_id':first['event_id'],'execution_permitted':False})
                self.assertEqual(stale.json()['blockers'],['MODEL_RELEASE_CHANGED_BEFORE_INFER'])
                registry.activate(None,expected_current='B',rollback=True)
                restored=client.get('/v1/snapshot',headers=headers).json()
                self.assertEqual(restored['event_id'],first['event_id'])
                (a/'manifest.json').write_text('{}')
                rejected=client.get('/v1/programgarden/signal',headers=headers)
                self.assertEqual(rejected.status_code,200)
                self.assertEqual(rejected.json()['reason'],'MODEL_RELEASE_REJECTED')
                self.assertIsNone(app.state.ledger.circuit())
            client.close();app.state.ledger.close()


if __name__=='__main__':unittest.main()
