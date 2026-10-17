import copy
import pytest
import httpx
from services.trading.bplus.evidence.asof import snapshot
from services.trading.bplus.evidence.ls_marketdata import probe


def fact(**patch):
    return dict(name='rate',contract='MNQZ26',source_sha256='a'*64,version='v1',value=4.,observed_at='2026-10-15T12:00:00Z',published_at='2026-10-15T12:00:00Z',received_at='2026-10-15T12:00:01Z',available_at='2026-10-15T12:00:02Z',receipt_kind='FIRST_LIVE_RECEIPT')|patch


def test_asof_hash_reproducible_and_future_revision_absent():
    x=fact();y=fact(value=9.,available_at='2026-10-15T13:00:00Z')
    a=snapshot([x,y],'2026-10-15T12:30:00Z');b=snapshot([y,x],'2026-10-15T12:30:00Z')
    assert a==b and a['values']=={'rate':4.} and not a['execution_permitted']


@pytest.mark.parametrize('patch,reason',[
 ({'received_at':None},'NOT_MEASURED'),({'receipt_kind':'HISTORICAL_BACKFILL'},'NOT_MEASURED'),
 ({'contract':'NQZ26'},'CONTRACT_MISMATCH'),({'available_at':'2026-10-15T11:00:00Z'},'BACKDATED'),
 ({'published_at':'2026-10-15T13:00:00Z','available_at':'2026-10-15T13:00:00Z'},'FUTURE'),
 ({'observed_at':'2026-10-10T12:00:00Z'},'STALE'),({'source_sha256':'bad'},'SOURCE_IDENTITY')])
def test_asof_negative_cases(patch,reason):
    a=snapshot([fact(**patch)],'2026-10-15T12:30:00Z')
    assert a['no_trade'] and reason in a['excluded'][0]['reason']


def test_conflicting_revision_not_first_wins():
    assert snapshot([fact(),fact(value=5.)],'2026-10-15T12:30:00Z')['no_trade']


def test_no_credentials_no_network_and_symbol_guard():
    with httpx.Client(transport=httpx.MockTransport(lambda r:pytest.fail('NETWORK'))) as c:
        assert probe('','','NQZ26',client=c)['external_requests']==0
        for bad in ('NQ_CONTINUOUS','ESZ26','MNQ','NQZ26/../account'):
            with pytest.raises(ValueError):probe('x','y',bad,client=c)


def test_quote_only_endpoint_identity_and_no_secrets_in_receipt():
    calls=[]
    def response(req):
        calls.append(req)
        return httpx.Response(200,json={'access_token':'secret-token'} if len(calls)==1 else {'rsp_cd':'00000','o3105OutBlock':{'Symbol':'NQZ26','TrdP':'22000','OvsDate':'secret-token','TrdTm':'secret-key'}})
    with httpx.Client(transport=httpx.MockTransport(response)) as c:r=probe('secret-key','secret-value','NQZ26',client=c)
    assert r['status']=='SNAPSHOT_ONLY' and r['role']=='ANALYSIS_ONLY' and not r['real_time_verified']
    assert 'secret' not in str(r) and r['account_requests']==0 and calls[1].headers['tr_cd']=='o3105'


def minute_grid():
    import pandas as pd
    times=pd.date_range('2026-10-15T12:01:00Z',periods=60,freq='min')
    return pd.DataFrame({'decision_time_utc':[t.isoformat() for t in times],'segment_id':0,'session_date':'2026-10-15','contract':'MNQZ26','open':10.,'high':11.,'low':9.,'close':10.,'volume':2})


def test_all_minute_aggregates_are_complete_and_gap_protected():
    from services.axis2_stage1.market_qa import aggregate
    p=minute_grid()
    for m in (1,5,10,15,60):
        a=aggregate(p,m);assert len(a)==60//m and a.volume.eq(m*2).all()
        assert len(aggregate(p.drop(index=3),m))<len(a)
    for patch in ('session_date','contract'):
        q=p.copy();q.loc[3,patch]='OTHER'
        assert len(aggregate(q,60))==0
    with pytest.raises(ValueError,match='UNIQUE_SORTED'):aggregate(p.iloc[::-1],5)
    with pytest.raises(ValueError,match='SUPPORTED'):aggregate(p,0)


def test_frozen_feature_rows_bind_contents_and_clock():
    from services.trading.bplus.w1.models import validate_feature_rows
    from services.trading.bplus.quant.core_ml.portable import core_digest
    f={'decision_time_utc':'2026-10-15T12:00:00Z','values':{'return':.01}}
    f['feature_vector_hash']=core_digest(f)
    r={'decision_time_utc':f['decision_time_utc'],'contract':'MNQZ26','features':f}
    validate_feature_rows([r])
    with pytest.raises(ValueError,match='UNIQUE_SORTED'):validate_feature_rows([r,r])
    f['values']['return']=100.
    with pytest.raises(ValueError,match='FEATURE_VECTOR_HASH'):validate_feature_rows([r])


def test_acceptance_denominator_and_actual_news_not_overridden_by_goal():
    from services.trading.bplus.evidence.acceptance import assess
    spec={'checks':[{'stage':'S3','required':['GOLD_AUTHORIZED_READONLY_EXPORT_OR_EXPLICIT_BLOCK']}]}
    row=dict(artifact_path='receipt.json',source_revision='a'*40,input_sha256='b'*64,test_command='pytest',result='Explicit absence',source_class='MISSING',status='BLOCKED_EXTERNAL')
    checks={'GOLD_AUTHORIZED_READONLY_EXPORT_OR_EXPLICIT_BLOCK':row}
    assert assess(spec,checks,actual_news_rows=0,g_int3='BLOCKED')['stages']['S3']['verified_pct']==0
    with pytest.raises(ValueError,match='ZERO_ACTUAL_NEWS'):assess(spec,{k:v|{'status':'PASS'} for k,v in checks.items()},actual_news_rows=0,g_int3='BLOCKED')
    with pytest.raises(ValueError,match='DENOMINATOR'):assess(spec,{},actual_news_rows=0,g_int3='BLOCKED')


def test_multiplicity_correction_and_dependent_fold_warning():
    from services.trading.bplus.evidence.statistics import holm,fold_sign_diagnostic
    assert holm([.01,.04,.03])==pytest.approx([.03,.06,.06])
    r=fold_sign_diagnostic([(str(i),[1.]*6) for i in range(24)])
    assert all(x['holm_adjusted_p']==.375 and not x['reject_at_05'] for x in r['candidates'])
    assert not r['validated_statistical_significance']
    with pytest.raises(ValueError):holm([float('nan')])
