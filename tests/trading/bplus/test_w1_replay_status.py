import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from services.api.trading import router
from services.trading.bplus.w1.status import status
from services.trading.bplus.w1.replay import percentiles
from services.trading.bplus.validation import content_hash


def test_w1_api_no_account_access_or_mutation():
    app=FastAPI();app.include_router(router)
    r=TestClient(app).get('/api/v1/trading/bplus/w1')
    assert r.status_code==200
    assert r.json()['execution_permitted'] is False and r.json()['approved_models']==0


def test_status_report_hash_and_release_locks(tmp_path):
    p=tmp_path/'report.json'
    x={'status':'ENGINEERING_PASS_RESEARCH_ONLY','execution_permitted':False,'approved_models':0}
    x['summary_hash']=content_hash(x);p.write_text(json.dumps(x))
    assert status(p)['status']=='ENGINEERING_PASS_RESEARCH_ONLY'
    x['approved_models']=1;x['summary_hash']=content_hash({k:v for k,v in x.items() if k!='summary_hash'});p.write_text(json.dumps(x))
    assert status(p)['status']=='INVALID_REPORT' and status(p)['approved_models']==0
    p.write_text('{')
    assert status(p)['status']=='INVALID_REPORT'


def test_deadline_statistics_include_tail_and_overruns():
    p=percentiles([0,1,2,3,50]);assert p['p50']==2 and p['p99']>45
    assert p['count']==5 and p['over_45_seconds']==1
    assert percentiles([])['p99'] is None
