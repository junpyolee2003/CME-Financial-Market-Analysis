"""Synthetic protocol QA; these bars are never counted as received LS data."""
from datetime import datetime,timedelta,timezone
import json,sqlite3,hashlib
import httpx,pytest
from services.trading.bplus.evidence.market_history import AnalysisArchive,collect_pages,import_probe
from services.trading.ls_mnq_history import StagingArchive,HistoryError


def page(minute,*,next_time='',price='100',symbol='NQZ26'):
 return {'rsp_cd':'00000','o3103OutBlock':{'shcode':symbol,'cts_date':'20261016' if next_time else '', 'cts_time':next_time,'timediff':-14},'o3103OutBlock1':[{'date':'20261016','time':minute,'open':price,'high':price,'low':price,'close':price,'volume':'10'}]}


def client(responses,seen):
 def respond(r):
  seen.append(r)
  if r.url.path.endswith('/oauth2/token'):return httpx.Response(200,json={'access_token':'PRIVATE_TEST_TOKEN'})
  return httpx.Response(200,json=responses.pop(0))
 return httpx.Client(transport=httpx.MockTransport(respond))


def clock():
 at=datetime(2026,10,17,13,tzinfo=timezone.utc)
 while True:
  at+=timedelta(microseconds=1);yield at.isoformat()


def test_paginated_capture_resume_original_values_conflicts_and_no_keys(tmp_path):
 seen=[];times=clock();sleeps=[];path=tmp_path/'new-nq.db'
 with AnalysisArchive(path,'NQZ26') as a:
  with client([page('160000',next_time='155900')],seen) as c:
   r=collect_pages('PRIVATE_KEY','PRIVATE_SECRET','NQZ26',a,max_pages=1,client=c,sleep=sleeps.append,clock=lambda:next(times),source_class='SYNTHETIC_QA_ONLY')
  assert r['pages_received']==1 and a.load_checkpoint('NQZ26')['cursor']==('20261016','155900')
 with AnalysisArchive(path,'NQZ26') as a:
  with client([page('155900',next_time='155800')],seen) as c:
   collect_pages('K','S','NQZ26',a,max_pages=1,resume=True,client=c,sleep=sleeps.append,clock=lambda:next(times),source_class='SYNTHETIC_QA_ONLY')
  assert json.loads(seen[-1].content)['o3103InBlock']['cts_time']=='155900'
  with client([page('160000',price='101')],seen) as c:
   collect_pages('K','S','NQZ26',a,max_pages=1,client=c,sleep=sleeps.append,clock=lambda:next(times),source_class='SYNTHETIC_QA_ONLY')
  e=a.export();assert len(e['records'])==2 and e['records'][-1]['close']=='100' and e['records'][-1]['quarantined']
  assert a.load_checkpoint('NQZ26')['cursor']==('20261016','155800')
  assert 'PRIVATE' not in json.dumps(e) and all(s>=1.1 for s in sleeps)
  assert collect_pages('','','NQZ26',a)['external_requests']==0
  with pytest.raises(HistoryError,match='CLOSED'):
   a.close();a.export()


def test_default_mnq_archive_guard_unchanged_and_original_untouched(tmp_path):
 path=tmp_path/'original.db';a=StagingArchive(path);before=path.read_bytes()
 with pytest.raises(HistoryError):a.summary('NQZ26')
 with pytest.raises(HistoryError,match='ORIGINAL_ARCHIVE'):AnalysisArchive(path,'NQZ26')
 assert path.read_bytes()==before
 with AnalysisArchive(tmp_path/'nq.db','NQZ26') as a:
  with pytest.raises((HistoryError,OSError)):AnalysisArchive(tmp_path/'nq.db','NQZ26')
 with pytest.raises(HistoryError,match='IDENTITY'):AnalysisArchive(tmp_path/'nq.db','MNQZ26')


def test_page_evidence_and_bars_checkpoint_commit_atomically(tmp_path):
 times=clock();seen=[]
 with AnalysisArchive(tmp_path/'a.db','NQZ26') as a:
  with a._connect() as db:db.execute("create trigger fail before insert on chart_pages begin select raise(abort,'INJECTED'); end")
  with client([page('160000',next_time='155900')],seen) as c:
   with pytest.raises(sqlite3.IntegrityError):collect_pages('K','S','NQZ26',a,max_pages=1,client=c,sleep=lambda _:None,clock=lambda:next(times),source_class='SYNTHETIC_QA_ONLY')
  assert a.export()['records']==[] and a.checkpoint_status('NQZ26')=='NOT_CAPTURED'


@pytest.mark.parametrize('responses',[
 [page('160000',next_time='155900'),page('160000',next_time='155800')],
 [page('160000',next_time='155900'),page('155900',next_time='155900')],
 [page('160000',symbol='MNQZ26')]])
def test_wrong_contract_and_no_progress_stop_without_retry(tmp_path,responses):
 seen=[];times=clock()
 with AnalysisArchive(tmp_path/'a.db','NQZ26') as a,client(responses,seen) as c:
  with pytest.raises(HistoryError):collect_pages('K','S','NQZ26',a,max_pages=2,client=c,sleep=lambda _:None,clock=lambda:next(times),source_class='SYNTHETIC_QA_ONLY')
  assert len(seen)<=3


def test_existing_pc_probe_import_idempotent_no_cursor_or_first_receipt_forgery(tmp_path):
 times=clock();at=next(times);later=next(times)
 from services.trading.ls_mnq_history import normalize_rows
 rows=normalize_rows(page('160000')['o3103OutBlock1'])
 source={'version':'s0.nq.o3103.single_page.v1','symbol':'NQZ26','status':'HISTORICAL_NQ_PAGE_RECEIVED','requested_at_utc':at,'response_received_at_utc':later,'response_sha256':'a'*64,'http_status':200,'account_requests':0,'orders':0,'execution_permitted':False,'bar_count':1,'bars':rows,'earliest_exchange_local':'20261016160000','latest_exchange_local':'20261016160000','provider_timediff_uninterpreted':'-14','more_pages_indicated':True}
 path=tmp_path/'already_captured.json';path.write_text(json.dumps(source));before=path.read_bytes()
 with AnalysisArchive(tmp_path/'a.db','NQZ26') as a:
  first=import_probe(path,a);assert import_probe(path,a)==first
  assert len(a.export()['records'])==1 and not first['first_live_receipt_verified']
  assert a.checkpoint_status('NQZ26')=='NOT_CAPTURED' and first['source_received_at_utc']==later
 assert path.read_bytes()==before


def test_prospective_document_is_not_a_historical_numeric_feature(tmp_path):
 from services.trading.bplus.evidence.macro_receipts import capture_documents,eligible_document
 times=clock()
 with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,text='SYNTHETIC_PUBLIC_DOCUMENT'))) as c:
  rows=capture_documents(tmp_path/'public',client=c,clock=lambda:next(times))
 assert len(rows)==4 and all(x['published_at_utc'] is None and x['numeric_model_features'] is None for x in rows)
 assert not eligible_document(rows[0],'2026-10-16T00:00:00Z')['visible_document']
 assert eligible_document(rows[0],'2026-10-18T00:00:00Z')['visible_document'] and eligible_document(rows[0],'2026-10-18T00:00:00Z')['decision']=='NO_TRADE'
