"""Policy accounting and bounded-runner rejection tests; no fabricated host pass."""
import json
import pytest
from services.trading.bplus.evidence.bounded_recovery import run, verify_receipt
from services.trading.bplus.integration.portable import scoped_permissions


@pytest.mark.parametrize('budget',[0,-1,1801,float('nan'),True])
def test_invalid_recovery_budget_refused_before_output(tmp_path,budget):
    out=tmp_path/'new'
    with pytest.raises(ValueError):run(out,code_commit='a'*40,budget_seconds=budget)
    assert not out.exists()


def test_existing_output_preserved(tmp_path):
    (tmp_path/'prior').write_text('unchanged')
    with pytest.raises(FileExistsError):run(tmp_path,code_commit='a'*40)
    assert (tmp_path/'prior').read_text()=='unchanged'


def test_claimed_receipt_without_evidence_refused(tmp_path):
    (tmp_path/'receipt.json').write_text(json.dumps({'status':'PASS_TESTED','receipt_hash':'a'*64}))
    with pytest.raises(ValueError,match='HASH_MISMATCH'):verify_receipt(tmp_path)


@pytest.mark.parametrize('value',[None,'true',1])
def test_portable_unknown_safety_is_not_true(value):
    data={'price_processed':True,'technical_ready':True,'news_ready':False,'model_ready':False,
          'proposal_present':True,'mode':'OFFLINE_PAPER','safety':{'ledger_integrity':value}}
    r=scoped_permissions(data)
    assert r['price_calculation_allowed'] and not r['offline_fake_request_allowed']
    assert not r['external_order_permitted']
