"""Protocol fixtures are SYNTHETIC_QA_ONLY, never actual NQ market evidence."""
from datetime import datetime,timedelta
import copy,json
from zipfile import ZipFile
import pandas as pd
import pytest
from services.trading.bplus.evidence.asof import digest,utc
from services.trading.bplus.evidence.work3_market import validate_export,read_bundle,frame,completed_frames,attach_nq,shadow_inputs,sha
from services.trading.bplus.evidence.clock_alignment import compare_exports


def fixture(symbol='NQZ26',count=120):
    rows=[];bars=[];at=datetime(2026,10,16,10,1)
    for i in range(count):
        t=at+timedelta(minutes=i);price=100+i*.25
        r={'symbol':symbol,'provider_local_label':t.strftime('%Y%m%d%H%M%S'),'open':str(price),'high':str(price+.25),
          'low':str(price-.25),'close':str(price),'volume':'1','source_received_at_utc':'2026-10-17T14:01:00Z','quarantined':False}
        rows.append(r);bars.append({'local_date':t.strftime('%Y%m%d'),'local_time':t.strftime('%H%M%S'),**{k:r[k] for k in ('open','high','low','close','volume')}})
    return {'version':'work2.ls.chart.archive.v1','symbol':symbol,'source_class':'HISTORICAL_BACKFILL_NOT_FIRST_LIVE_RECEIPT',
      'execution_permitted':False,'official_clock_verified':False,'continuous_series_verified':False,
      'records':rows,'data_hash':digest(rows),'pages':[{'symbol':symbol,'bars':bars,'execution_permitted':False,
        'source_class':'SYNTHETIC_QA_ONLY','requested_at_utc':'2026-10-17T14:00:00Z',
        'response_received_at_utc':'2026-10-17T14:01:00Z','wire_response_sha256':digest('SYNTHETIC_QA_ONLY')}]}


def bundle(tmp_path):
    nq,mnq=fixture(),fixture('MNQZ26');nqraw=json.dumps(nq).encode();mnqraw=json.dumps(mnq).encode()
    a=compare_exports(nq,mnq);a['input_sha256']={'nq':sha(nqraw),'mnq':sha(mnqraw)};a.pop('alignment_hash');a['alignment_hash']=digest(a)
    araw=json.dumps(a).encode();path=tmp_path/'synthetic.zip'
    with ZipFile(path,'w') as z:
        for n,b in [('nq.json',nqraw),('mnq.json',mnqraw),('alignment.json',araw)]:z.writestr(n,b)
    expected={'zip_sha256':sha(path.read_bytes()),'n_q':{'raw_json_sha256':sha(nqraw),'rows':120},
      'm_n_q':{'raw_json_sha256':sha(mnqraw),'rows':120},'alignment':{'json_sha256':sha(araw)}}
    return path,expected


def test_all_file_record_page_alignment_receipts_recomputed(tmp_path):
    path,expected=bundle(tmp_path);before=path.read_bytes();objects,r=read_bundle(path,expected)
    assert r['paired_provider_labels']==120 and r['contracts']['NQZ26']['rows']==120
    assert not r['continuous_nq_verified'] and not r['official_clock_attested'] and not r['execution_permitted']
    assert path.read_bytes()==before
    with pytest.raises(ValueError,match='ZIP_SHA'):read_bundle(path,expected|{'zip_sha256':'a'*64})
    changed=copy.deepcopy(expected);changed['n_q']['raw_json_sha256']='a'*64
    with pytest.raises(ValueError,match='JSON_SHA'):read_bundle(path,changed)


@pytest.mark.parametrize('change,reason',[
 (lambda p:p['records'][0].update(symbol='MNQZ26'),'CONTRACT'),
 (lambda p:p['records'][0].update(close='100.1'),'QUARTER'),
 (lambda p:p['records'][0].update(high='99.75'),'OHLC'),
 (lambda p:p['records'][0].update(quarantined=True),'QUARANTINE'),
 (lambda p:p['records'][0].update(source_received_at_utc='2026-10-17T15:00:00Z'),'RECEIPT'),
 (lambda p:p['records'].append(p['records'][-1]),'SORTED_UNIQUE')])
def test_mutated_or_inconsistent_records_never_become_evidence(change,reason):
    p=fixture();change(p);p['data_hash']=digest(p['records'])
    with pytest.raises(ValueError,match=reason):validate_export(p,symbol='NQZ26')


def test_strict_mask_retro_visibility_and_shadow_lock():
    nq=completed_frames(frame(fixture()));mnq=frame(fixture('MNQZ26'))
    strict=attach_nq(mnq,nq);retro=attach_nq(mnq,nq,mode='EXPLORATORY_RETROSPECTIVE')
    assert strict.nq_features_present.sum()==0 and retro.nq_features_present.sum()>0
    gates=shadow_inputs(retro,digest('SYNTHETIC_QA_ONLY'))
    assert len(gates)==120 and all(g['strategy']=='NO_TRADE' and g['quantity']==0 for g in gates)
    assert all('G_INT3_BLOCKED' in g['blockers'] and 'MODEL_NOT_APPROVED' in g['blockers'] for g in gates)


def test_wrong_expiry_and_unsorted_target_fail_closed():
    nq=completed_frames(frame(fixture('NQH27')))
    with pytest.raises(ValueError,match='EXPIRY'):attach_nq(frame(fixture('MNQZ26')),nq)
    bad=frame(fixture());bad.loc[0,'contract']='NQH27'
    with pytest.raises(ValueError,match='ONE_CONTRACT'):completed_frames(bad)


def test_complete_windows_keep_max_constituent_receipt_and_no_gap_carry():
    prices=frame(fixture());prices.loc[0,'price_received_at_utc']='2026-10-18T00:00:00Z'
    frames=completed_frames(prices)
    assert frames[5].iloc[0].feature_available_at_utc=='2026-10-18T00:00:00+00:00'
    # Missing 11:01 minute opens a new segment; the prior completed 60m
    # feature cannot leak through as the new segment starts at11:02.
    p=fixture();p['records'].pop(60)
    segmented=frame(p);f=completed_frames(segmented)
    target=frame(fixture('MNQZ26'))
    joined=attach_nq(target,f,mode='EXPLORATORY_RETROSPECTIVE')
    at=joined[joined.provider_local_label=='20261016110200'].iloc[0]
    assert at.nq_1m_missing==False and at.nq_60m_missing==True
    assert len(f[5])==23


def test_future_suffix_cannot_change_prior_features():
    nq=fixture();target=frame(fixture('MNQZ26',count=20))
    a=attach_nq(target,completed_frames(frame(nq)),mode='EXPLORATORY_RETROSPECTIVE')
    nq['records'][100]['close']='99999.0';nq['records'][100]['high']='99999.0'
    b=attach_nq(target,completed_frames(frame(nq)),mode='EXPLORATORY_RETROSPECTIVE')
    pd.testing.assert_frame_equal(a,b)
