"""Engineering contracts only, explicitly synthetic and no release evidence."""
from copy import deepcopy
import pytest
from services.trading.bplus.w1.contracts import envelope, validate_envelope
from services.trading.bplus.validation import content_hash

AT = '2026-10-16T10:00:00+00:00'


def args():
    return dict(role='RETROSPECTIVE', contract='MNQZ26', decision_time_utc=AT,
                source_id='SYNTHETIC_CONTRACT_TEST', source_hash='a'*64)


def feature():
    x = dict(decision_time_utc=AT, values={'x':1.}, missing_mask={'x':False},
             provenance={'x':dict(role='RETROSPECTIVE_NOT_PIT_VERIFIED',
               available_at=AT, published_at=None,
               received_at='2026-10-17T10:00:00+00:00')})
    x['feature_vector_hash'] = content_hash(x)
    return x


def test_archive_collection_receipt_preserved_without_historical_receipt_claim():
    f = feature(); e = envelope('FeatureSnapshot', f, **args())
    assert e['received_at_utc'] is None
    assert e['payload'] == f
    assert e['execution_permitted'] is False


@pytest.mark.parametrize('key',['available_at','published_at','observation_time'])
def test_future_feature_even_in_research_rejected(key):
    f=feature();f['provenance']['x'][key]='2026-10-17T10:00:00+00:00'
    f['feature_vector_hash']=content_hash({k:v for k,v in f.items() if k!='feature_vector_hash'})
    with pytest.raises(ValueError,match='FUTURE_FEATURE'):
        envelope('FeatureSnapshot', f, **args())


def test_feature_tampering_is_not_hidden_by_outer_envelope_hash():
    f=feature();f['values']['x']=2.
    with pytest.raises(ValueError,match='FEATURE_HASH'):
        envelope('FeatureSnapshot',f,**args())


@pytest.mark.parametrize('contract',['NQZ26','MNQ_CONTINUOUS','MNQ','MNQZ26x'])
def test_analysis_or_unknown_instrument_never_enters_execution_contract(contract):
    with pytest.raises(ValueError,match='ACTUAL_MNQ_MONTH'):
        envelope('MarketEvent',{},**(args()|{'contract':contract}))


def test_role_and_hash_binding():
    e=envelope('MarketEvent',{},**args())
    with pytest.raises(ValueError,match='ROLE_ISOLATION'):
        validate_envelope(e,role='SYNTHETIC_QA')
    e['role']='SYNTHETIC_QA'
    with pytest.raises(ValueError,match='HASH_MISMATCH'):validate_envelope(e)


def test_forward_requires_actual_measured_receipt_and_rejects_late_decision():
    with pytest.raises(ValueError,match='MEASURED_FORWARD_RECEIPT'):
        envelope('MarketEvent',{},**(args()|{'role':'SEALED_FORWARD'}))
    with pytest.raises(ValueError,match='FUTURE_AVAILABILITY'):
        envelope('MarketEvent',{},**(args()|{'role':'SEALED_FORWARD',
                 'received_at_utc':'2026-10-17T00:00:00+00:00','available_at_utc':AT}))


def test_research_approval_or_transport_flag_cannot_hide_inside_payload():
    with pytest.raises(ValueError,match='UNAPPROVED_RESEARCH'):
        envelope('StrategyCandidate',{'release_status':'APPROVED'},**args())
    with pytest.raises(ValueError,match='PAYLOAD_EXECUTION_LOCKED'):
        envelope('ExecutionEvent',{'execution_permitted':True},**args())


def test_naive_or_non_utc_input_rejected():
    for at in ['2026-10-16T10:00:00','2026-10-16T19:00:00+09:00']:
        with pytest.raises(ValueError,match='EXPLICIT_UTC'):
            envelope('MarketEvent',{},**(args()|{'decision_time_utc':at}))
