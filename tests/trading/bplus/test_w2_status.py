import json
from fastapi import FastAPI
from fastapi.testclient import TestClient
from services.api.trading import router
from services.trading.bplus.w2.status import status
from services.trading.bplus.validation import content_hash


def test_published_w2_route_is_readonly_locked_without_cloud_entitlement():
    app=FastAPI();app.include_router(router)
    r=TestClient(app).get('/api/v1/trading/bplus/w2')
    assert r.status_code==200 and r.json()['cloud_deployed'] is False
    assert r.json()['execution_permitted'] is False and r.json()['approved_models']==0


def test_forged_deployment_receipt_not_accepted_as_current_hosting(tmp_path):
    p=tmp_path/'evidence.json'
    x={'execution_permitted':False,'approved_models':0,'cloud_status':'CLOUD_HOSTING_PENDING_COUPON',
       'cloud_deployed':True,'hosted_native_verified':True}
    x['summary_hash']=content_hash(x);p.write_text(json.dumps(x))
    r=status(p);assert r['status']=='INVALID_REPORT' and r['cloud_deployed'] is False
