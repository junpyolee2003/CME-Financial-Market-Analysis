"""Immutable first observations of public macro documents, not historical PIT.

Only fixed public BLS/Federal Reserve URLs; no credentials, current-value fills
or inference of release times from an HTTP receipt. Sources may be unavailable.
"""
from datetime import datetime,timezone
from hashlib import sha256
import json,os,re
from zoneinfo import ZoneInfo
from pathlib import Path
import httpx
from .asof import digest,utc

SOURCES={'CPI':'https://www.bls.gov/news.release/cpi.htm',
         'NFP':'https://www.bls.gov/news.release/empsit.htm',
         'FOMC_CALENDAR':'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm',
         'H15_RATES':'https://www.federalreserve.gov/releases/h15/'}


def capture_documents(out,*,client=None,clock=lambda:datetime.now(timezone.utc).isoformat()):
    out=Path(out);out.mkdir(parents=True,exist_ok=False);owned=client is None;c=client or httpx.Client(timeout=20,follow_redirects=False)
    rows=[]
    try:
        for source,url in SOURCES.items():
            row={'source_id':source,'source_url':url,'request_started_at_utc':clock(),
                'published_at_utc':None,'observation_period':None,'vintage_id':None,
                'origin':'CURRENT_PUBLIC_DOCUMENT_FIRST_OBSERVED_NOW','historical_first_receipt_verified':False,
                'numeric_model_features':None,'execution_permitted':False}
            try:
                with c.stream('GET',url,headers={'User-Agent':'CME-Research-ReadOnly/1.0'}) as r:
                    row['http_status']=r.status_code
                    data=bytearray()
                    for block in r.iter_bytes():
                        if len(data)+len(block)>2*1024*1024:raise ValueError('PUBLIC_DOCUMENT_SIZE_LIMIT')
                        data.extend(block)
                row['response_received_at_utc']=clock();utc(row['response_received_at_utc'])
                row['body_sha256']=sha256(data).hexdigest();row['bytes']=len(data)
                row['status']='DOCUMENT_RECEIVED_UNPARSED' if r.status_code==200 else 'PUBLIC_SOURCE_HTTP_ERROR'
                if r.status_code==200:
                    path=out/(source+'.public.html');fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
                    with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
                # Keep source observation time, publication and first system
                # receipt distinct. No fabricated historical timestamp.
                row['available_at_utc']=row['response_received_at_utc']
            except (httpx.HTTPError,ValueError,OSError) as e:
                row.update(status='COLLECTION_ERROR',error_type=type(e).__name__)
            row['receipt_hash']=digest(row);rows.append(row)
        (out/'receipts.json').write_text(json.dumps(rows,indent=2)+'\n');return rows
    finally:
        if owned:c.close()


def eligible_document(row,decision):
    # Document capture alone never produces a numeric approved feature.
    return {'visible_document':bool(row.get('available_at_utc') and utc(row['available_at_utc'])<=utc(decision)),
            'numeric_feature':None,'historical_pit_verified':False,'decision':'NO_TRADE','execution_permitted':False}


def audit_publications(directory):
    """Parse the explicit BLS embargo line; no HTTP Date/publication conflation.

    This is a separate derivative, leaving all capture receipts/bodies intact.
    Fed schedule pages do not have a single indicator publication/vintage.
    """
    root=Path(directory);rows=json.loads((root/'receipts.json').read_text());result=[]
    for original in rows:
        r=dict(original);r.pop('receipt_hash',None)
        r['publication_parser']='bls.explicit.embargo.line.v1'
        if r.get('http_status')==200:
            data=(root/(r['source_id']+'.public.html')).read_bytes()
            if sha256(data).hexdigest()!=r['body_sha256']:raise ValueError('PUBLIC_DOCUMENT_CUSTODY_HASH_MISMATCH')
            text=data.decode('utf-8',errors='replace')
            if r['source_id'] in ('CPI','NFP'):
                matches=re.findall(r'Transmission of material in this (?:news )?release is embargoed until\s+(?:(USDL-\d{2}-\d+)\s+)?([0-9]+:[0-9]{2})\s*([ap])\.m\.\s*\(ET\)\s+\w+,\s+(\w+\s+\d{1,2},\s+\d{4})(?:[^\S\r\n]+(USDL-\d{2}-\d+))?',text)
                if len(matches)==1:
                    leading,tm,ampm,date,trailing=matches[0]
                    if bool(leading)==bool(trailing):raise ValueError('EXPLICIT_SINGLE_BLS_VINTAGE_REQUIRED')
                    vintage=leading or trailing
                    local=datetime.strptime(date+' '+tm+' '+ampm.upper()+'M','%B %d, %Y %I:%M %p').replace(tzinfo=ZoneInfo('America/New_York'))
                    pub=local.astimezone(timezone.utc)
                    if pub>utc(r['response_received_at_utc']):raise ValueError('DOCUMENT_PUBLICATION_AFTER_RECEIPT_REVIEW_REQUIRED')
                    r.update(published_at_utc=pub.isoformat(),vintage_id=vintage,
                        status='EXPLICIT_PUBLICATION_PARSED_RECEIPT_STILL_PROSPECTIVE_ONLY')
            else:r['publication_parser']='NOT_A_SINGLE_RELEASE_DOCUMENT'
        r['historical_first_receipt_verified']=False;r['numeric_model_features']=None
        r['receipt_hash']=digest(r);result.append(r)
    return result
