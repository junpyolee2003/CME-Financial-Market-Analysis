"""Pure arithmetic and native contract tests; no source credentials or host."""
import copy
from datetime import datetime,timedelta,timezone
import pytest
from services.trading.bplus.w2.portable import cfa_completed,technical_completed
from services.trading.bplus.w2.pg_native import TOLERANCES, workflow, _native_expected
from scripts.validate_w2_programgarden import fixtures
from services.trading.bplus.policy import portable_decide
from scripts.validate_bplus_programgarden import fixtures as policy_fixtures


def bars():
    at=datetime(2026,10,1,tzinfo=timezone.utc)
    return [{'decision_time_utc':(at+timedelta(minutes=5*i)).isoformat(),
             'close':29000.+i*i*.25,'volume':100.+i,'contract':'MNQZ26','segment_id':1,'complete':True} for i in range(22)]


def test_native_research_all_twelve_forecasts_remain_locked():
    data=next(iter(fixtures().values()));result=_native_expected(data)
    assert len(result['forecasts'])==12 and len(result['ensembles'])==3
    assert result['decision']['side']=='FLAT' and result['decision']['quantity']==0
    assert not result['decision']['fake_entry_eligible'] and not result['execution_permitted']
    assert all(p['release_status']=='RESEARCH' for p in result['forecasts'].values())
    assert all('STRATEGY_NOT_APPROVED_OR_PAUSED' in r['reasons'] for r in result['decision']['selection']['rejected'])


def test_native_model_hash_tampering_fails():
    data=copy.deepcopy(next(iter(fixtures().values())));data['models']['5:ridge']['horizon_minutes']=15
    with pytest.raises(ValueError,match='MODEL_HASH_MISMATCH'):_native_expected(data)


def test_native_feature_hash_tampering_fails():
    data=copy.deepcopy(next(iter(fixtures().values())));data['features']['version']='wrong'
    with pytest.raises(ValueError,match='FEATURE_HASH_MISMATCH'):_native_expected(data)


def test_native_workflow_no_broker_or_credentials():
    spec=workflow(next(iter(fixtures().values())))
    assert spec['credentials']==[]
    assert [n['type'] for n in spec['nodes']]==['StartNode','CodeNode']
    assert TOLERANCES['discrete_required_fraction']==1.


def test_cfa_causal_prefix_and_defined_warmup():
    bs=bars();result=cfa_completed(bs)
    assert len(result)==8 and result['cfa.tsmom15']>0 and result['cfa.downside_vol20']==0
    with pytest.raises(ValueError,match='22_COMPLETED'):cfa_completed(bs[:-1])


@pytest.mark.parametrize('change',[{'segment_id':2},{'contract':'MNQH27'},{'complete':False},
                                   {'decision_time_utc':'2026-10-01T02:00:00+00:00'}])
def test_cfa_boundaries_and_incomplete_bars_rejected(change):
    bs=bars();bs[-1].update(change)
    with pytest.raises(ValueError):cfa_completed(bs)


def test_cfa_missing_volume_denominator_is_not_neutral():
    bs=bars()
    for b in bs:b['volume']=0.
    assert cfa_completed(bs)['cfa.abnormal_volume20'] is None


def test_cfa_constant_price_risk_ratios_are_missing():
    bs=bars()
    for b in bs:b['close']=29000.
    r=cfa_completed(bs)
    assert r['cfa.risk_momentum15'] is None and r['cfa.risk_momentum60'] is None and r['cfa.shock_z20'] is None


@pytest.mark.parametrize('case',['soft_pause','hard_lock','unknown_order','margin_zero','expanded_unapproved'])
def test_native_qa_risk_context_cannot_bypass_independent_policy(case):
    result=portable_decide(policy_fixtures()[case])
    assert result['quantity']==0 and result['side']=='FLAT'
    assert result['fake_entry_eligible'] is False and result['execution_permitted'] is False


def test_native_technical_matches_original_causal_vectorized_implementation():
    import math
    import pandas as pd
    from services.trading.bplus.quant.retrospective.features import indicator_frame
    at=datetime(2026,10,1,tzinfo=timezone.utc)
    source=[]
    for i in range(240):
        close=29000.+i*.25+math.sin(i/3)*10
        source.append({'decision_time_utc':(at+timedelta(minutes=5*i)).isoformat(),
            'open':close-1,'high':close+2,'low':close-3,'close':close,'volume':100+i%19,
            'contract':'MNQZ26','segment_id':1,'complete':True})
    reference=indicator_frame(pd.DataFrame(source),'5m').iloc[-1]
    actual=technical_completed(source,'5m',5)
    assert len(actual)==22
    for name,value in actual.items():
        if pd.isna(reference[name]):assert value is None
        else:assert value==pytest.approx(reference[name],abs=1e-9,rel=1e-9)
    # Appending a later observation cannot modify a calculation on the prefix.
    prior=technical_completed(source[:-1],'5m',5)
    assert prior==technical_completed(source[:239],'5m',5)
