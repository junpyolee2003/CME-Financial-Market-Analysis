"""Bounded local LS NQ/MNQ chart capture. Keys remain on the local machine.

Reuse the existing o3103 parser/immutable first-seen and revision quarantine.
This is a *separate*, single-contract analysis archive, never an order ledger.
Wire hashes and sanitized page projections are different custody claims.
"""
from contextlib import contextmanager,closing
from datetime import datetime,timezone
from hashlib import sha256
import json,os,re,sqlite3,time,uuid
from pathlib import Path
import httpx
from services.trading.ls_mnq_history import StagingArchive,HistoryError,parse_page,_oauth,CHART_URL,normalize_rows,MAX_PAGES,MAX_PAGE_SIZE,MIN_PACE_SECONDS
from .asof import digest,utc

ANALYSIS_CONTRACT=re.compile(r'^(?:MNQ|NQ)[FGHJKMNQUVXZ][0-9]{2}$')
VERSION='work2.ls.chart.archive.v1'


def now():return datetime.now(timezone.utc).isoformat()


class AnalysisArchive(StagingArchive):
    contract_pattern=ANALYSIS_CONTRACT
    def __init__(self,path,symbol):
        if not ANALYSIS_CONTRACT.fullmatch(symbol):raise HistoryError('EXACT_ANALYSIS_CONTRACT_REQUIRED')
        self.path=Path(path);self.symbol=symbol;self.closed=False;self.guard=None
        if self.path.is_symlink():raise HistoryError('ARCHIVE_SYMLINK_REJECTED')
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.guard=open(str(self.path)+'.writer.lock','a+b');os.chmod(self.guard.name,0o600)
        try:
            self.guard.seek(0)
            if os.name=='nt':
                import msvcrt
                if self.guard.read(1)==b'':self.guard.write(b'0');self.guard.flush()
                self.guard.seek(0);msvcrt.locking(self.guard.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if self.path.exists():
                with closing(sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
                    if db.execute('pragma integrity_check').fetchall()!=[('ok',)]:raise HistoryError('ANALYSIS_ARCHIVE_CORRUPT_NO_REPAIR')
                    if not db.execute("select 1 from sqlite_master where name='chart_identity'").fetchone():raise HistoryError('EXISTING_ORIGINAL_ARCHIVE_NOT_MODIFIABLE')
                    identity=db.execute('select version,symbol from chart_identity').fetchall()
                    if identity!=[(VERSION,symbol)]:raise HistoryError('SINGLE_CONTRACT_ARCHIVE_IDENTITY_MISMATCH')
            else:
                super().__init__(self.path)
                with self._connect() as db:
                    db.execute('create table chart_identity(version text,symbol text)')
                    db.execute('insert into chart_identity values(?,?)',(VERSION,symbol))
                    db.execute('create table chart_pages(hash text primary key,payload text not null)')
                    for action in ('UPDATE','DELETE'):
                        db.execute(f"create trigger immutable_pages_{action} before {action} on chart_pages begin select raise(abort,'IMMUTABLE_PAGE'); end")
            os.chmod(self.path,0o600)
        except BaseException:
            self.close();raise
    @contextmanager
    def _connect(self):
        if self.closed:raise HistoryError('ANALYSIS_ARCHIVE_CLOSED')
        with super()._connect() as db:
            if db.execute('PRAGMA journal_mode').fetchone()[0].lower()!='delete':raise HistoryError('ANALYSIS_DELETE_JOURNAL_POLICY_REQUIRED')
            yield db
    def _record_page_evidence(self,db,evidence):
        if not isinstance(evidence,dict) or evidence.get('symbol')!=self.symbol:raise HistoryError('BOUND_PAGE_EVIDENCE_REQUIRED')
        db.execute('insert into chart_pages values(?,?)',(digest(evidence),json.dumps(evidence,sort_keys=True,allow_nan=False)))
    def append_page(self,contract,*args,**kwargs):
        if contract!=self.symbol:raise HistoryError('SINGLE_CONTRACT_ARCHIVE_IDENTITY_MISMATCH')
        return super().append_page(contract,*args,**kwargs)
    def export(self):
        with self._connect() as db:
            rows=db.execute('select local_date,local_time,o,h,l,c,volume,received_utc from raw_bars where contract=? order by local_date,local_time',(self.symbol,)).fetchall()
            conflicts={d+t for d,t in db.execute('select distinct local_date,local_time from bar_revisions where contract=?',(self.symbol,))}
            pages=[json.loads(x[0]) for x in db.execute('select payload from chart_pages order by rowid')]
        records=[dict(symbol=self.symbol,provider_local_label=r[0]+r[1],open=r[2],high=r[3],low=r[4],close=r[5],volume=r[6],source_received_at_utc=r[7],quarantined=r[0]+r[1] in conflicts) for r in rows]
        return {'version':VERSION,'symbol':self.symbol,'instrument_role':'NQ_SINGLE_CONTRACT_ANALYSIS_ONLY' if self.symbol.startswith('NQ') else 'MNQ_SINGLE_CONTRACT_RESEARCH',
          'records':records,'pages':pages,'source_class':'HISTORICAL_BACKFILL_NOT_FIRST_LIVE_RECEIPT',
          'official_clock_verified':False,'continuous_series_verified':False,'execution_permitted':False,'data_hash':digest(records)}
    def close(self):
        self.closed=True
        if self.guard and not self.guard.closed:self.guard.close()
    def __enter__(self):return self
    def __exit__(self,*args):self.close()


def collect_pages(key,secret,symbol,archive,*,max_pages=20,readcnt=180,pace_seconds=1.1,resume=False,
                  client=None,sleep=time.sleep,clock=now,source_class='LOCAL_LS_AUTHENTICATED_CAPTURE'):
    if not ANALYSIS_CONTRACT.fullmatch(symbol) or symbol!=archive.symbol:raise HistoryError('EXACT_ANALYSIS_CONTRACT_REQUIRED')
    if type(max_pages) is not int or not 1<=max_pages<=MAX_PAGES or type(readcnt) is not int or not 1<=readcnt<=MAX_PAGE_SIZE:raise HistoryError('BOUNDED_CHART_REQUEST_REQUIRED')
    if not MIN_PACE_SECONDS<=pace_seconds<=60:raise HistoryError('UNSAFE_REQUEST_PACING')
    if source_class not in ('LOCAL_LS_AUTHENTICATED_CAPTURE','SYNTHETIC_QA_ONLY'):raise HistoryError('SOURCE_CLASS_REQUIRED')
    if not key or not secret:return {'status':'LOCAL_CAPTURE_REQUIRES_EXISTING_PC_KEYS','known_local_NQ_access':'USER_VERIFIED_O3105_AND_O3103','external_requests':0,'execution_permitted':False}
    capture_checkpoint=resume or archive.checkpoint_status(symbol)=='NOT_CAPTURED'
    cp=archive.load_checkpoint(symbol) if resume else {}
    cursor=cp.get('cursor');header=cp.get('header_key','');oldest=cp.get('oldest_local');count=cp.get('pages_committed',0);seen=set()
    owned=client is None;c=client or httpx.Client(timeout=15,follow_redirects=False);requests=1;received=0
    try:
        token=_oauth(c,key,secret)
        for i in range(max_pages):
            # Applies after OAuth and across separate resume calls, not only pages.
            sleep(pace_seconds);requested=clock();requests+=1
            r=c.post(CHART_URL,headers={'authorization':'Bearer '+token,'content-type':'application/json; charset=UTF-8','tr_cd':'o3103','tr_cont':'Y' if cursor else 'N','tr_cont_key':header if cursor else ''},
                json={'o3103InBlock':{'shcode':symbol,'ncnt':1,'readcnt':readcnt,'cts_date':cursor[0] if cursor else '', 'cts_time':cursor[1] if cursor else ''}})
            arrived=clock();utc(requested);utc(arrived)
            if utc(arrived)<utc(requested):raise HistoryError('RECEIPT_CLOCK_REGRESSION')
            if r.status_code!=200:raise HistoryError('CHART_HTTP_ERROR')
            page=parse_page(r.json(),r.headers,symbol);rows=page['rows'];next_cursor=page['next_cursor']
            if not rows:break
            new_oldest=rows[0]['local_date']+rows[0]['local_time']
            if oldest and new_oldest>=oldest:raise HistoryError('CHART_CURSOR_NOT_MOVING_BACKWARD')
            if next_cursor and (next_cursor==cursor or next_cursor in seen):raise HistoryError('REPEATED_HISTORY_CURSOR')
            evidence={'version':'work2.chart.page.v1','symbol':symbol,'source_class':source_class,
              'requested_at_utc':requested,'response_received_at_utc':arrived,
              'request_cursor':list(cursor) if cursor else None,'next_cursor':list(next_cursor) if next_cursor else None,
              'wire_response_sha256':sha256(r.content).hexdigest(),'wire_hash_independently_verified':False,
              'provider_timediff_uninterpreted':page['provider_timediff'],'bars':rows,
              'first_live_receipt_verified':False,'official_clock_verified':False,'execution_permitted':False}
            archive.append_page(symbol,rows,next_cursor,arrived,page['provider_timediff'],
                checkpoint=(page['header_key'],new_oldest,count+i+1) if capture_checkpoint else None,page_evidence=evidence)
            received+=1
            if not next_cursor:break
            seen.add(next_cursor);cursor=next_cursor;header=page['header_key'];oldest=new_oldest
        return {'status':'HISTORICAL_PAGES_STAGED_UNVERIFIED_CLOCK','symbol':symbol,'pages_received':received,'external_requests':requests,
          'account_requests':0,'orders':0,'source_class':source_class,'execution_permitted':False,**archive.summary(symbol)}
    except (httpx.HTTPError,ValueError,KeyError,TypeError) as exc:
        raise HistoryError('CAPTURE_STOPPED_NO_RETRY_'+(str(exc) if isinstance(exc,HistoryError) else type(exc).__name__)) from None
    finally:
        if owned:c.close()


def import_probe(path,archive):
    """Import the *existing* 30-bar PC projection; never repeat its query."""
    path=Path(path)
    if not path.is_file() or path.is_symlink() or path.stat().st_size>1024*1024:raise HistoryError('BOUNDED_LOCAL_PROBE_REQUIRED')
    body=path.read_bytes();p=json.loads(body)
    input_hash=sha256(body).hexdigest()
    with archive._connect() as db:
        for record, in db.execute('select payload from chart_pages'):
            previous=json.loads(record)
            if previous.get('input_sha256')==input_hash:return previous
    allowed={'version','symbol','instrument_role','requested_at_utc','external_requests','account_requests','orders','continuous_series_verified','real_time_verified','official_bar_clock_verified','execution_permitted','status','reason','response_received_at_utc','http_status','response_sha256','bar_count','bars','earliest_exchange_local','latest_exchange_local','provider_timediff_uninterpreted','more_pages_indicated','source_scope'}
    if set(p)-allowed or p.get('version')!='s0.nq.o3103.single_page.v1' or p.get('status')!='HISTORICAL_NQ_PAGE_RECEIVED' or p.get('symbol')!=archive.symbol:raise HistoryError('SANITIZED_NQ_PROBE_SCHEMA_REQUIRED')
    if p.get('account_requests')!=0 or p.get('orders')!=0 or p.get('execution_permitted') is not False:raise HistoryError('MARKETDATA_ONLY_RECEIPT_REQUIRED')
    if p.get('http_status')!=200 or not re.fullmatch('[a-f0-9]{64}',p.get('response_sha256','')):raise HistoryError('RESPONSE_HASH_REQUIRED')
    if not isinstance(p.get('bars'),list) or len(p['bars'])>60:raise HistoryError('BOUNDED_PROBE_ROWS')
    fields={'local_date','local_time','open','high','low','close','volume'}
    if any(not isinstance(r,dict) or set(r)!=fields for r in p['bars']):raise HistoryError('SANITIZED_BAR_FIELDS_REQUIRED')
    rows=normalize_rows([{'date':r['local_date'],'time':r['local_time'],**{k:r[k] for k in ('open','high','low','close','volume')}} for r in p['bars']])
    if type(p.get('bar_count')) is not int or len(rows)!=p.get('bar_count') or not rows:raise HistoryError('PROBE_COUNT_MISMATCH')
    if p.get('earliest_exchange_local')!=rows[0]['local_date']+rows[0]['local_time'] or p.get('latest_exchange_local')!=rows[-1]['local_date']+rows[-1]['local_time']:raise HistoryError('PROBE_RANGE_MISMATCH')
    for k in ('requested_at_utc','response_received_at_utc'):utc(p[k])
    if utc(p['response_received_at_utc'])<utc(p['requested_at_utc']):raise HistoryError('RECEIPT_CLOCK_REGRESSION')
    evidence={'version':'work2.imported.probe.v1','symbol':archive.symbol,'input_sha256':sha256(body).hexdigest(),
       'wire_response_sha256':p['response_sha256'],'wire_hash_independently_verified':False,'source_received_at_utc':p['response_received_at_utc'],
       'imported_at_utc':now(),'bars':rows,'provider_timediff_uninterpreted':p.get('provider_timediff_uninterpreted'),
       'first_live_receipt_verified':False,'execution_permitted':False}
    # Original probe did not export the continuation keys. No synthetic cursor.
    archive.append_page(archive.symbol,rows,None,p['response_received_at_utc'],p.get('provider_timediff_uninterpreted'),page_evidence=evidence)
    return evidence
