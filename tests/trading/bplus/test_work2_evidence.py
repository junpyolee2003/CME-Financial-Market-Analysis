"""Synthetic engineering QA; no live news, accounts, orders or entitlements."""
import json
import pytest
from tests.trading.bplus.test_gold_news_export import synthetic_event
from tests.trading.bplus.test_s04_news_numeric import bars
from scripts.export_gold_news_to_bridge import convert_events
from services.trading.bplus.evidence.news_reactions import analyze
from services.trading.bplus.evidence.durability import soak


def test_missing_real_export_never_becomes_synthetic_news_success():
    r=analyze(None,bars(),asof='2026-10-17T13:00:00Z')
    assert r['actual_news_rows']==r['reaction_rows']==0
    assert r['status'].startswith('BLOCKED') and not r['execution_permitted']


def test_reactions_are_deduped_outcomes_with_classification_clocks(tmp_path):
    row=convert_events([synthetic_event()],exported_at_utc='2026-10-17T00:00:00Z')[0]
    path=tmp_path/'news.jsonl';path.write_text(json.dumps(row)+'\n'+json.dumps(row)+'\n')
    before=analyze(path,bars(),asof='2026-10-15T12:00:02Z',source_class='SYNTHETIC_QA_ONLY')
    assert before['reaction_rows']==0
    after=analyze(path,bars(),asof='2026-10-15T13:00:00Z',source_class='SYNTHETIC_QA_ONLY')
    assert after['reaction_rows']==5 and after['independent_event_count']==1 and after['actual_news_rows']==0
    assert all(r['source_class']=='OUTCOME_LABEL_NOT_FEATURE' for r in after['outcomes'])
    assert after['decision']=='NO_TRADE' and after['news_direction_probability'] is None
    assert analyze(path,bars(),asof='2026-10-15T13:00:00Z',source_class='SYNTHETIC_QA_ONLY')==after


def test_unknown_edits_quarantine_whole_reaction_batch(tmp_path):
    row=convert_events([synthetic_event()],exported_at_utc='2026-10-17T00:00:00Z')[0]
    path=tmp_path/'news.jsonl';path.write_text(json.dumps(row)+'\n'+json.dumps(row|{'bodyHash':'a'*64})+'\n')
    with pytest.raises(ValueError,match='QUARANTINED'):analyze(path,bars(),asof='2026-10-17T13:00:00Z')


def test_backfilled_price_receipt_is_not_backdated_label_maturity(tmp_path):
    row=convert_events([synthetic_event()],exported_at_utc='2026-10-17T00:00:00Z')[0]
    path=tmp_path/'news.jsonl';path.write_text(json.dumps(row)+'\n')
    prices=[b|{'price_received_at_utc':'2026-10-16T00:00:00Z'} for b in bars()]
    r=analyze(path,prices,asof='2026-10-15T13:00:00Z',source_class='SYNTHETIC_QA_ONLY')
    assert r['nonmissing_outcomes']==0
    assert all(x['label_available_at']=='2026-10-16T00:00:00+00:00' for x in r['outcomes'])


@pytest.mark.parametrize('text',[
 b'Transmission of material in this release is embargoed until\n8:30 a.m. (ET) Wednesday, October 14, 2026 USDL-26-1574',
 b'Transmission of material in this news release is embargoed until USDL-26-1574\n8:30 a.m. (ET) Wednesday, October 14, 2026'])
def test_explicit_publication_parser_separates_receipt_and_detects_tamper(tmp_path,text):
    from hashlib import sha256
    from services.trading.bplus.evidence.macro_receipts import audit_publications
    body=tmp_path/'CPI.public.html';body.write_bytes(text)
    row={'source_id':'CPI','http_status':200,'body_sha256':sha256(text).hexdigest(),
      'response_received_at_utc':'2026-10-17T13:18:00Z','available_at_utc':'2026-10-17T13:18:00Z'}
    (tmp_path/'receipts.json').write_text(json.dumps([row]))
    r=audit_publications(tmp_path)[0]
    assert r['published_at_utc']=='2026-10-14T12:30:00+00:00'
    assert r['available_at_utc']==row['available_at_utc'] and r['vintage_id']=='USDL-26-1574'
    assert r['numeric_model_features'] is None and not r['historical_first_receipt_verified']
    body.write_bytes(b'changed')
    with pytest.raises(ValueError,match='CUSTODY'):audit_publications(tmp_path)


def test_target_preflight_fails_before_any_ledger_write(tmp_path,monkeypatch):
    import services.trading.bplus.evidence.durability as module
    monkeypatch.setattr(module,'target_inventory',lambda p:{'wsl_ext4_target_available':False})
    r=soak(tmp_path,seconds=86400)
    assert r['actual_elapsed_seconds']==0 and r['G_INT3']=='BLOCKED'
    assert list(tmp_path.iterdir())==[] and not r['long_soak_24h_pass']


def test_short_control_measures_elapsed_and_preserves_snapshot_and_locks(tmp_path):
    r=soak(tmp_path,seconds=1,interval=.1,control=True)
    assert r['status']=='COMPLETED' and r['actual_elapsed_seconds']>=1
    assert r['transactions']>0 and not r['audit_chain']['unclosed_transactions']
    assert r['G_INT3']=='BLOCKED' and not r['long_soak_24h_pass'] and not r['execution_permitted']


def test_soak_storage_failure_never_retries_or_reports_pass(tmp_path,monkeypatch):
    import services.trading.bplus.evidence.durability as module
    def broken(*a,**k):raise OSError('SYNTHETIC_DISK_FAILURE')
    monkeypatch.setattr(module,'AuditedSQLite',broken)
    with pytest.raises(OSError):soak(tmp_path,seconds=1,control=True)
    failure=json.loads(next(tmp_path.glob('work2_soak_*/failure.json')).read_text())
    assert failure['status']=='FAILED_CLOSED' and failure['transactions']==0
    assert not failure['long_soak_24h_pass'] and failure['G_INT3']=='BLOCKED'


def test_missing_pc_keys_cli_is_nonzero_without_marketdata_requests(tmp_path,monkeypatch,capsys):
    import scripts.work2_capture_history as cli
    monkeypatch.setattr(cli,'read_demo_credentials',lambda p:('',''))
    monkeypatch.setattr('sys.argv',['capture','--symbol','NQZ26','--out',str(tmp_path/'capture')])
    assert cli.main()==2
    result=json.loads(capsys.readouterr().out)
    assert result['external_requests']==0 and result['rows']==0
    assert result['status']=='LOCAL_CAPTURE_REQUIRES_EXISTING_PC_KEYS'


def test_capture_comparison_rejects_tampered_record_hash(tmp_path):
    from scripts.work2_compare_history import read_export
    path=tmp_path/'capture.json'
    path.write_text(json.dumps({'version':'work2.ls.chart.archive.v1','records':[],
      'data_hash':'0'*64,'execution_permitted':False}))
    with pytest.raises(ValueError,match='SCHEMA_HASH'):read_export(path)
