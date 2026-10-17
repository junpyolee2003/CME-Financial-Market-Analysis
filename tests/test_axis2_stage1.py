"""Synthetic fault fixtures only; no synthetic rows enter the delivered datasets."""
from datetime import datetime,timezone
from pathlib import Path
import json
import pandas as pd
import pytest
from services.axis2_stage1.pit import join_frame,join,validate_events
from services.axis2_stage1.market_qa import close_utc,regular_open,aggregate
from services.axis2_stage1.runner import temporal_split,completed_context,dictionary
from services.axis2_stage1.sources import cpi_events,source_eligibility

HASH='a'*64
REG={'X':{'pit_class':'PIT_READY','source_id':'TEST_SYNTHETIC','evidence_sha256':[HASH],'max_age_days':60}}

def event(value=1,available='2026-09-11T12:31:00+00:00',observed='2026-08-01'):
    return dict(feature_id='X',value=value,published_at_utc='2026-09-11T12:30:00+00:00',available_at_utc=available,observed_for=observed,source_id='TEST_SYNTHETIC',vintage_id='v1',evidence_sha256=HASH,pit_class='PIT_READY')

def prices(stamps):return pd.DataFrame({'decision_time_utc':stamps,'close':[100.]*len(stamps)})

def test_exact_publication_buffer_boundary():
    p=prices(['2026-09-11T12:30:00+00:00','2026-09-11T12:31:00+00:00'])
    j,r=join_frame(p,pd.DataFrame([event()]),REG)
    assert pd.isna(j['axis1__X'].iloc[0]) and j['axis1__X'].iloc[1]==1
    assert j['axis1__X__missing'].tolist()==[True,False] and r['future_feature_violations']==0


def test_revision_updates_own_period_not_latest_observation():
    events=[event(),{**event(2,'2026-09-12T12:31:00+00:00'),'vintage_id':'v2'},
            {**event(999,'2026-09-13T12:31:00+00:00','2026-07-01'),'vintage_id':'old-month-revision'}]
    j,_=join_frame(prices(['2026-09-11T13:00:00+00:00','2026-09-12T13:00:00+00:00','2026-09-13T13:00:00+00:00']),pd.DataFrame(events),REG)
    assert j['axis1__X'].tolist()==[1,2,2]


def test_future_mutation_does_not_change_past():
    p=prices(['2026-09-11T13:00:00+00:00'])
    a,_=join_frame(p,pd.DataFrame([event()]),REG)
    b,_=join_frame(p,pd.DataFrame([event(),{**event(9,'2026-09-12T12:31:00+00:00'),'vintage_id':'future'}]),REG)
    pd.testing.assert_frame_equal(a,b)


@pytest.mark.parametrize('field,value,error',[
    ('available_at_utc','2026-09-11T12:29:00+00:00','AVAILABILITY'),
    ('available_at_utc','2026-09-11T12:31:00','UTC_ANNOTATION'),
    ('value',float('inf'),'INVALID_FEATURE'),('value',float('nan'),'MISSING_PIT'),
    ('evidence_sha256','b'*64,'UNREGISTERED'),('source_id','UNTRUSTED','UNREGISTERED'),
    ('pit_class','CONDITIONAL','FEATURE_NOT_APPROVED'),('observed_for','2026-10-01','UNPUBLISHED')])
def test_bad_provenance_fails_closed(field,value,error):
    with pytest.raises(ValueError,match=error):validate_events(pd.DataFrame([{**event(),field:value}]),REG)


def test_conflicting_vintage_and_no_event_fail_closed():
    with pytest.raises(ValueError,match='CONFLICTING'):validate_events(pd.DataFrame([event(),event(2)]),REG)
    with pytest.raises(ValueError,match='NO_PIT_EVENTS'):validate_events(pd.DataFrame(columns=event().keys()),REG)


def test_expiry_missing_not_fabricated():
    j,r=join_frame(prices(['2027-01-01T00:00:00+00:00']),pd.DataFrame([event()]),REG)
    assert pd.isna(j['axis1__X'].iloc[0]) and r['rows_with_real_axis1']==0
    assert not j.execution_permitted.any()


def test_partial_success_preserves_other_source():
    registry={**REG,'Y':{**REG['X']}}
    events=pd.DataFrame([event(),{**event(2,'2026-09-12T12:31:00+00:00'),'feature_id':'Y'}])
    j,_=join_frame(prices(['2026-09-11T13:00:00+00:00']),events,registry)
    assert j.axis1_nonmissing_features.iloc[0]==1 and pd.isna(j['axis1__Y'].iloc[0])


def test_io_preserves_security_and_attachment_flags(tmp_path):
    p,e,o=[tmp_path/x for x in ('p.csv','e.csv','out.csv')]
    prices(['2026-09-11T13:00:00+00:00']).to_csv(p,index=False)
    pd.DataFrame([event()]).to_csv(e,index=False)
    join(p,e,o,registry=REG);result=pd.read_csv(o)
    assert result.axis1_features_attached.all() and not result.execution_permitted.any()
    with pytest.raises(ValueError,match='ORDERED'):
        join_frame(prices(['2026-09-11T13:00:00+00:00']*2),pd.DataFrame([event()]),REG)
    with pytest.raises(ValueError,match='COLLISION'):
        join_frame(result,pd.DataFrame([event()]),REG)


@pytest.mark.parametrize('label',['20260308023000','20261101013000'])
def test_dst_nonexistent_or_ambiguous_rejected(label):
    with pytest.raises(ValueError,match='DST_'):close_utc(label)


def test_ct_offsets_and_regular_session_edges():
    assert close_utc('20260701090000').hour==14
    assert close_utc('20260105090000').hour==15
    assert regular_open(close_utc('20261012160000'))
    assert not regular_open(close_utc('20261012160100'))
    assert not regular_open(close_utc('20261012170000'))
    assert regular_open(close_utc('20261012170100'))
    assert not regular_open(close_utc('20261010120000'))


def grid(start='2026-09-14T12:01:00+00:00',n=30):
    t=pd.date_range(start,periods=n,freq='min')
    return pd.DataFrame({'decision_time_utc':[x.isoformat() for x in t],'segment_id':0,'session_date':'2026-09-14',
                         'open':100.,'high':102.,'low':99.,'close':101.,'volume':2})


def test_completed_bars_and_gap_protection():
    p=grid();assert len(aggregate(p,5))==6 and len(aggregate(p,15))==2
    assert aggregate(p,5).volume.eq(10).all()
    q=p.drop(index=2).copy();q.loc[q.index>2,'segment_id']=1
    assert len(aggregate(q,5))==5 and len(aggregate(q,15))==1
    c=completed_context(q,[(5,aggregate(q,5)),(15,aggregate(q,15))])
    assert c.loc[c.index<5,'m5__missing'].all()
    assert not c.loc[c.index==9,'m5__missing'].iloc[0]


def test_aggregate_context_never_carries_across_segment():
    p=grid();p.loc[p.index>=15,'segment_id']=1
    c=completed_context(p,[(5,aggregate(p,5))])
    assert c.loc[15:18,'m5__missing'].all()
    assert c.loc[19,'m5__close']==101


def test_chronological_split_targets_purge_and_embargo():
    p=grid(n=300)
    # Adjacent synthetic sessions exercise purge despite actual overnight gaps.
    p['session_date']=[f's{i//60}' for i in range(300)]
    q,r=temporal_split(p)
    assert r['target_split_violations']==0
    assert set(q.split)=={'train','validation','test','PURGED','EMBARGO'}
    assert q.loc[q.split.eq('train'),'target_end_15m_utc'].dropna().max()<q.loc[q.partition.eq('validation'),'decision_time_utc'].min()
    d=dictionary(q,{})
    assert all(c['role']=='TARGET' or c['role']=='MASK' for c in d if c['column'].startswith('target_'))


def test_target_never_crosses_gap_or_segment():
    p=grid(n=100);p['session_date']=[f's{i//20}' for i in range(100)]
    p.loc[p.index>=10,'segment_id']=1
    q,_=temporal_split(p)
    assert q.loc[0:9,'target_return_15m'].isna().all()


def test_bls_missing_header_fails_closed(tmp_path):
    (tmp_path/'cpi_08122026.html').write_text('<html>current CPI without release history</html>')
    with pytest.raises(ValueError,match='PUBLICATION_HEADER'):cpi_events(tmp_path)


def test_source_catalog_excludes_frozen_days_predictions(tmp_path):
    c=source_eligibility(tmp_path,{},pd.DataFrame())
    selected=c.loc[c.source_id.eq('PART6_PART7_5D_10D')].iloc[0]
    assert selected.pit_class=='NOT_PIT_SAFE' and not selected.included_in_this_build
    assert not c.execution_permitted.any()


def test_verifier_rejects_serialized_hash_tampering(tmp_path):
    from services.axis2_stage1.verify import verify
    (tmp_path/'data.csv').write_text('tampered')
    (tmp_path/'release_manifest.json').write_text(json.dumps({'output_sha256':{'data.csv':'0'*64}}))
    with pytest.raises(ValueError,match='OUTPUT_HASH_MISMATCH'):verify(tmp_path)


def test_dictionary_distinguishes_value_units_from_provenance():
    j,_=join_frame(prices(['2026-09-11T13:00:00+00:00']),pd.DataFrame([event()]),REG)
    d={x['column']:x for x in dictionary(j,{'X':{**REG['X'],'unit':'INDEX'}})}
    assert d['axis1__X']['unit']=='INDEX'
    assert d['axis1__X__published_at_utc']['unit']=='UTC_ISO8601'
    assert d['axis1__X__age_seconds']['unit']=='SECONDS'
    assert d['axis1__X__missing']['unit']=='BOOLEAN'


def test_same_value_different_registered_file_at_same_availability_is_conflict():
    other='b'*64
    reg={**REG,'X':{**REG['X'],'evidence_sha256':[HASH,other]}}
    mutated={**event(), 'evidence_sha256':other}
    with pytest.raises(ValueError,match='CONFLICTING_SIMULTANEOUS_VINTAGE_PROVENANCE'):
        validate_events(pd.DataFrame([event(),mutated]),reg)


def test_same_value_different_vintage_same_available_time_is_conflict():
    mutated={**event(), 'vintage_id':'v2'}
    with pytest.raises(ValueError,match='CONFLICTING_SIMULTANEOUS_VINTAGE_PROVENANCE'):
        validate_events(pd.DataFrame([event(),mutated]),REG)


def test_identical_retransmission_is_not_conflicting_vintage():
    rows=validate_events(pd.DataFrame([event(),event()]),REG)
    assert len(rows)==2
    joined,_=join_frame(prices(['2026-09-11T13:00:00+00:00']),
                        pd.DataFrame([event(),event()]),REG)
    assert joined['axis1__X'].iloc[0]==1
    assert joined['execution_permitted'].iloc[0] == False
