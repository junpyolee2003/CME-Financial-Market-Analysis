from copy import deepcopy
import pytest
from services.trading.bplus.w2.contracts import make_request,validate_request,response
from services.trading.bplus.validation import content_hash


def request(**kwargs):
    return make_request('STATUS',{},role='RETROSPECTIVE',request_id='qa:request',manifest_hash='a'*64,**kwargs)


def test_protocol_hash_roles_and_no_cloud_authority():
    r=request();assert validate_request(r,expected_manifest_hash='a'*64)==r
    assert response(r['request_id'],{})['cloud_state']=='CLOUD_HOSTING_PENDING_COUPON'
    with pytest.raises(ValueError,match='ROLE_ISOLATION'):validate_request(r,expected_role='SYNTHETIC_QA')
    with pytest.raises(ValueError,match='MANIFEST_MISMATCH'):validate_request(r,expected_manifest_hash='b'*64)


@pytest.mark.parametrize('operation',['ORDER','CANCEL','AMEND','ACTIVATE','QUERY_ACCOUNT'])
def test_account_and_order_operations_do_not_exist(operation):
    with pytest.raises(ValueError,match='OPERATION'):
        make_request(operation,{},role='SYNTHETIC_QA',request_id='q',manifest_hash='a'*64)


def test_credentials_and_unknown_fields_not_persisted_into_protocol():
    with pytest.raises(ValueError,match='CREDENTIALS'):
        make_request('PROCESS',{'nested':{'api_key':'SYNTHETIC_NEVER_REAL'}},role='SYNTHETIC_QA',request_id='q',manifest_hash='a'*64)
    r=request();r['target_url']='https://example.invalid'
    with pytest.raises(ValueError,match='SCHEMA_FIELDS'):validate_request(r)


def test_nq_and_tampering_cannot_enter_loopback_executor():
    with pytest.raises(ValueError,match='EXACT_MNQ'):request(contract='NQZ26')
    r=request();r['payload']['x']=1
    with pytest.raises(ValueError,match='HASH_MISMATCH'):validate_request(r)


def test_date_does_not_unlock_transport():
    r=make_request('STATUS',{'now':'2026-10-19T00:00:00+00:00'},role='RETROSPECTIVE',request_id='post-open',manifest_hash='a'*64)
    assert r['execution_permitted'] is False
    r['execution_permitted']=True;r['request_hash']=content_hash({k:v for k,v in r.items() if k!='request_hash'})
    with pytest.raises(ValueError,match='EXECUTION_LOCKED'):validate_request(r)
