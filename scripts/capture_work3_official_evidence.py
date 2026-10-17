"""Fixed official public URLs only. No LS auth/account/market-data API calls."""
import argparse,json,sys,os
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from services.trading.bplus.evidence.asof import digest
from services.trading.bplus.evidence.work3_market import sha
from services.trading.bplus.evidence.macro_receipts import audit_publications

SOURCES={
 'CME_ROLL':('https://www.cmegroup.com/trading/equity-index/rolldates.html','ROLL_CONVENTION_NOT_PROVIDER_CHAIN'),
 'CME_GLOBEX':('https://www.cmegroup.com/trading-hours.html','MULTI_VENUE_CALENDAR_REQUIRES_PRODUCT_DATE_ROWS'),
 'CME_MNQ':('https://www.cmegroup.com/markets/equities/nasdaq/micro-e-mini-nasdaq-100.contractSpecs.html','MNQ_SPEC_DYNAMIC_TABLE'),
 'CME_NQ':('https://www.cmegroup.com/markets/equities/nasdaq/e-mini-nasdaq-100.contractSpecs.html','NQ_SPEC_DYNAMIC_TABLE'),
 'CME_MNQ_KO':('https://www.cmegroup.com/ko/markets/equities/nasdaq/micro-e-mini-nasdaq-100.html','TRANSLATED_SPEC_POTENTIAL_STALE_HALT_CONFLICT'),
 'CME_OCT12_SETTLEMENT':('https://www.cmegroup.com/tools-information/holiday-calendar/files/2026/columbus-day-holiday-settlement-times-2026.pdf','SETTLEMENT_NOT_TRADING_SESSION'),
 'LS_O3103':('https://openapi.ls-sec.co.kr/apiservice','PUBLIC_CATALOG_NOT_CLOCK_ATTESTATION'),
 'NFP_20260904':('https://www.bls.gov/news.release/archives/empsit_09042026.htm','PUBLISHED_ARCHIVE_NOT_ORIGINAL_SYSTEM_RECEIPT'),
 'NFP_20261002':('https://www.bls.gov/news.release/archives/empsit_10022026.htm','PUBLISHED_ARCHIVE_NOT_ORIGINAL_SYSTEM_RECEIPT'),
 'FOMC_20260916':('https://www.federalreserve.gov/newsevents/pressreleases/monetary20260916a.htm','OFFICIAL_STATEMENT_NOT_HISTORICAL_SYSTEM_RECEIPT'),
 'H15_20261016':('https://www.federalreserve.gov/releases/h15/20261016/','DATED_RELEASE_NOT_HISTORICAL_SYSTEM_RECEIPT'),
}


def capture(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False);rows=[]
    with httpx.Client(timeout=20,follow_redirects=False) as c:
        for name,(url,scope) in SOURCES.items():
            d=out/name;d.mkdir(mode=0o700)
            r={'id':name,'url':url,'evidence_scope':scope,'requested_at_utc':datetime.now(timezone.utc).isoformat(),
               'historical_first_receipt_verified':False,'official_provider_clock_attested':False,'execution_permitted':False}
            try:
                with c.stream('GET',url,headers={'User-Agent':'CME-ReadOnly-Research/1.0'}) as response:
                    raw=bytearray()
                    for b in response.iter_bytes():
                        if len(raw)+len(b)>4*1024*1024:raise ValueError('PUBLIC_EVIDENCE_SIZE_BOUND')
                        raw.extend(b)
                r.update(http_status=response.status_code,received_at_utc=datetime.now(timezone.utc).isoformat(),
                    body_sha256=sha(raw),bytes=len(raw),status='RECEIVED' if response.status_code==200 else 'HTTP_ERROR')
                if response.status_code==200:
                    filename='NFP.public.html' if name.startswith('NFP_') else 'document'+('.pdf' if name.endswith('SETTLEMENT') else '.html')
                    fd=os.open(d/filename,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
                    with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
                    if name.startswith('NFP_'):
                        original={'source_id':'NFP','source_url':url,'published_at_utc':None,'observation_period':None,'vintage_id':None,
                            'request_started_at_utc':r['requested_at_utc'],'response_received_at_utc':r['received_at_utc'],
                            'available_at_utc':r['received_at_utc'],'http_status':200,'body_sha256':r['body_sha256'],
                            'status':'ARCHIVE_NEWLY_OBSERVED','execution_permitted':False}
                        (d/'receipts.json').write_text(json.dumps([original],indent=2)+'\n')
                        parsed=audit_publications(d)[0]
                        r.update(published_at_utc=parsed.get('published_at_utc'),vintage_id=parsed.get('vintage_id'))
            except (httpx.HTTPError,OSError,ValueError) as e:r.update(status='COLLECTION_ERROR',error_type=type(e).__name__)
            r['receipt_hash']=digest(r);rows.append(r)
            (out/'receipts.json').write_text(json.dumps(rows,indent=2)+'\n')
    return rows


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);a=p.parse_args()
    print(json.dumps(capture(a.out),indent=2))
