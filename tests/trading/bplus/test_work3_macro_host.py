"""Synthetic release/protocol/host QA; never actual news or 24h evidence."""
import json
import pytest
from services.trading.bplus.evidence.work3_macro import nfp_facts,fomc_facts,snapshot_facts
from scripts.work3_host_acceptance import run


def receipt(**kw):
    return {'published_at_utc':'2026-10-02T12:30:00Z','received_at_utc':'2026-10-17T15:00:00Z',
      'id':'SYNTHETIC_RELEASE','vintage_id':'SYNTHETIC_V1','body_sha256':'a'*64}|kw


def test_actual_revision_arithmetic_and_observation_period_isolation():
    text='''<pre>THE EMPLOYMENT SITUATION - SEPTEMBER 2026
Both nonfarm payroll employment (+30,000) changed little.
The change in total nonfarm payroll employment for August was revised down by 100, from +1,000 to +900.</pre>'''
    facts=nfp_facts(text,receipt())
    assert [(f['observed_for'],f['value']) for f in facts]==[('2026-09-01',30000),('2026-08-01',900)]
    assert facts[1]['prior_reported_value']==1000 and all(f['surprise'] is None for f in facts)
    assert snapshot_facts(facts,'2026-10-16T00:00:00Z')['facts']==[]
    historical=snapshot_facts(facts,'2026-10-03T00:00:00Z',mode='PUBLICATION_HISTORY_ONLY')
    assert len(historical['facts'])==2 and not historical['operational_pit_approved']
    assert all(f['available_at_utc']=='2026-10-17T15:00:00+00:00' for f in facts)
    with pytest.raises(ValueError,match='ARITHMETIC'):nfp_facts(text.replace('down by 100','down by 200'),receipt())


def test_later_revision_never_overwrites_earlier_publication_view():
    early=nfp_facts('<pre>THE EMPLOYMENT SITUATION - AUGUST 2026 Total nonfarm payroll employment increased by 1,000 in August.</pre>',receipt(published_at_utc='2026-09-04T12:30:00Z'))
    late=nfp_facts('<pre>THE EMPLOYMENT SITUATION - SEPTEMBER 2026 Both nonfarm payroll employment (+30,000) changed little. The change for August was revised down by 100, from +1,000 to +900.</pre>',receipt())
    old=snapshot_facts(early+late,'2026-09-05T00:00:00Z',mode='PUBLICATION_HISTORY_ONLY')['facts']
    new=snapshot_facts(early+late,'2026-10-03T00:00:00Z',mode='PUBLICATION_HISTORY_ONLY')['facts']
    assert len(old)==1 and old[0]['value']==1000
    assert {f['observed_for']:f['value'] for f in new}=={'2026-08-01':900,'2026-09-01':30000}
    assert snapshot_facts(early+late,'2026-10-18T00:00:00Z')['facts']==[]


def test_fomc_fractional_bounds_and_explicit_release_clock_not_now():
    text='<p class="article__time">September 16, 2026</p> For release at 2:00 p.m. EDT The target range for the federal funds rate by 1/4 percentage point to 3-3/4 to 4 percent.'
    f=fomc_facts(text,receipt())
    assert [r['value'] for r in f]==[3.75,4.0] and f[0]['published_at_utc']=='2026-09-16T18:00:00+00:00'
    assert f[0]['available_at_utc']=='2026-10-17T15:00:00+00:00' and not f[0]['pit_verified']
    with pytest.raises(ValueError,match='ZONE_CONFLICT'):fomc_facts(text.replace('EDT','EST'),receipt())


def test_host_preflight_blocks_before_db_or_fault_creation(tmp_path,monkeypatch):
    import scripts.work3_host_acceptance as module
    monkeypatch.setattr(module,'target_inventory',lambda p:{'wsl_ext4_target_available':False})
    r=run(tmp_path)
    assert r['database_runs']==0 and r['long_soak_24h_pass'] is False and r['G_INT3']=='BLOCKED'
    assert list(tmp_path.iterdir())==[]
    with pytest.raises(ValueError,match='BOUNDED'):run(tmp_path,seconds=float('nan'))


def test_measured_short_soak_cannot_be_requested_24h_success(tmp_path,monkeypatch):
    import scripts.work3_host_acceptance as module
    import services.trading.bplus.w2.faults as w2
    import services.trading.bplus.w3.faults as w3
    monkeypatch.setattr(module,'target_inventory',lambda p:{'wsl_ext4_target_available':True,'target':{'fstype':'ext4'}})
    monkeypatch.setattr(w2,'run_crash_matrix',lambda p:{'passed':58})
    monkeypatch.setattr(w2,'run_storage_errors',lambda p:{'passed':15})
    monkeypatch.setattr(w3,'run',lambda p:{'passed':9})
    monkeypatch.setattr(module,'soak',lambda *a,**kw:{'status':'STOPPED','long_soak_24h_pass':False,'actual_elapsed_seconds':1.})
    r=run(tmp_path,seconds=86400)
    assert r['status']=='SOAK_INCOMPLETE_NOT_ACCEPTED' and not r['long_soak_24h_pass'] and r['G_INT3']=='BLOCKED'
