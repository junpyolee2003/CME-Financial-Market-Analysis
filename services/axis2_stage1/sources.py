"""Historical source qualification and BLS archived-publication adapter.

Dates in ALFRED are not intraday timestamps. Runtime ingestion today is never
backdated. Only exact, archived public-release content is admitted below.
"""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import hashlib,io,json,re,urllib.request
import pandas as pd
from bs4 import BeautifulSoup

CPI_ARCHIVES=('cpi_08122026','cpi_09112026','cpi_10142026')
FEATURES={'BLS_CPI_ALL_NSA_INDEX':'All items','BLS_CPI_CORE_NSA_INDEX':'All items less food and energy'}
SOURCE_ID='BLS_ARCHIVED_CPI_TABLE1_NSA'


def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def fetch_evidence(directory):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    receipts=[]
    urls={k:'https://www.bls.gov/news.release/archives/'+k+'.htm' for k in CPI_ARCHIVES}
    urls.update(cme_hours='https://www.cmegroup.com/trading-hours.html',mnq_specs='https://www.cmegroup.com/markets/equities/nasdaq/micro-e-mini-nasdaq-100.contractSpecs.html')
    for key,url in urls.items():
        p=directory/(key+'.html')
        if not p.exists():
            request=urllib.request.Request(url,headers={'User-Agent':'CME-Research-Stage1/1.0'})
            with urllib.request.urlopen(request,timeout=25) as r:data=r.read(8_000_000)
            p.write_bytes(data)
        receipts.append({'file':p.name,'url':url,'sha256':digest(p)})
    return receipts


def cpi_events(directory):
    rows=[];evidence=[]
    for key in CPI_ARCHIVES:
        p=Path(directory)/(key+'.html')
        text=p.read_text(encoding='utf-8');soup=BeautifulSoup(text,'html.parser')
        body=soup.get_text(' ',strip=True)
        header=body[body.find('Transmission'):body.find('Transmission')+550]
        stamp=re.search(r'(\d{1,2}):(\d\d)\s*a\.m\.\s*\(ET\)\s*\w+,\s*([A-Za-z]+)\s+(\d{1,2}),\s*(\d{4})',header)
        if not stamp or 'embargoed until' not in header:raise ValueError('BLS_EXACT_PUBLICATION_HEADER_MISSING')
        hour,minute,month,day,year=stamp.groups()
        local=datetime.strptime(f'{year} {month} {day} {hour}:{minute}','%Y %B %d %H:%M').replace(tzinfo=ZoneInfo('America/New_York'))
        published=local.astimezone(timezone.utc)
        if published.strftime('%m%d%Y')!=key.split('_')[1]:raise ValueError('BLS_ARCHIVE_DATE_MISMATCH')
        table=next((t for t in soup.find_all('table') if t.find('caption') and t.find('caption').get_text(' ',strip=True).startswith('Table 1. Consumer Price Index')),None)
        if table is None:raise ValueError('BLS_TABLE1_MISSING')
        frame=pd.read_html(io.StringIO(str(table)),displayed_only=False)[0]
        indexes=[c for c in frame.columns if c[0]=='Unadjusted indexes']
        if len(indexes)!=3:raise ValueError('BLS_NSA_INDEX_SCHEMA_CHANGED')
        file_hash=digest(p)
        for feature,label in FEATURES.items():
            found=frame.loc[frame.iloc[:,0].astype(str).eq(label)]
            if len(found)!=1:raise ValueError('BLS_SERIES_ROW_AMBIGUOUS')
            for column in indexes:
                month_label=re.sub(r'\s+',' ',column[1]).replace('.','')
                observed=datetime.strptime(month_label,'%b %Y').strftime('%Y-%m-%d')
                value=float(found.iloc[0][column])
                rows.append({'feature_id':feature,'value':value,'published_at_utc':published.isoformat(),
                    'available_at_utc':(published+timedelta(minutes=1)).isoformat(),'observed_for':observed,
                    'source_id':SOURCE_ID,'vintage_id':key,'evidence_sha256':file_hash,'pit_class':'PIT_READY',
                    'source_url':'https://www.bls.gov/news.release/archives/'+key+'.htm',
                    'availability_policy':'AUTHORITATIVE_PUBLICATION_PLUS_60S_RESEARCH_BUFFER_NOT_MEASURED_FEED_LATENCY'})
        evidence.append({'file':p.name,'sha256':file_hash,'published_at_utc':published.isoformat(),'table':'Table 1, unadjusted indexes',
                         'scope':'PUBLIC_HISTORICAL_AVAILABILITY_NOT_SYSTEM_RECEIPT'})
    events=pd.DataFrame(rows).sort_values(['available_at_utc','feature_id','observed_for']).reset_index(drop=True)
    registry={f:{'pit_class':'PIT_READY','source_id':SOURCE_ID,'max_age_days':60,'unit':'index_1982_84_100',
                 'evidence_sha256':sorted(events.loc[events.feature_id.eq(f),'evidence_sha256'].unique()),
                 'role':'FEATURE','horizon':'SLOW_MACRO_CONTEXT_NOT_INTRADAY_PREDICTION',
                 'revision_policy':'VINTAGE_ASOF_PER_OBSERVATION_THEN_LATEST_PUBLISHED_OBSERVATION',
                 'availability_policy':'PUBLICATION_PLUS_60S_RESEARCH_BUFFER'} for f in FEATURES}
    audit=[];state={}
    for r in events.to_dict('records'):
        identity=(r['feature_id'],r['observed_for']);prior=state.get(identity)
        audit.append({'feature_id':identity[0],'observed_for':identity[1],'vintage_id':r['vintage_id'],'value':r['value'],
                      'prior_value':prior,'is_revised':prior is not None and prior!=r['value'],'available_at_utc':r['available_at_utc']})
        state[identity]=r['value']
    return events,registry,evidence,pd.DataFrame(audit)


def source_eligibility(root,registry,events):
    root=Path(root);rows=[]
    def add(key,kind,pit,admitted,reason,path=None,policy=None):
        p=root/path if path else None
        rows.append({'source_id':key,'source_group':kind,'pit_class':pit,'included_in_this_build':admitted,
                     'reason':reason,'path':str(path or ''),'input_sha256':digest(p) if p and p.is_file() else '',
                     'availability_policy':policy or 'NO_VERIFIED_INTRADAY_AVAILABILITY',
                     'present':bool(p and p.is_file()),'execution_permitted':False})
    for key in registry:
        add(key,'BLS_ARCHIVE','PIT_READY',True,'Official archived unadjusted index values and explicit publication header; 60s research buffer',policy=registry[key]['availability_policy'])
        rows[-1].update(present=True,path='release/source_evidence.json',input_sha256=';'.join(registry[key]['evidence_sha256']))
    reg=root/'analysis/integration/part5b1/macro_series_registry.csv'
    if reg.is_file():
        for r in pd.read_csv(reg).to_dict('records'):
            if r.get('provider_id')=='fred':
                key=r['dataset_id'];add(key,'FRED_CURRENT_FINAL','NOT_PIT_SAFE',False,'Current-final values can contain revisions; date-level policy does not supply historical intraday vintages',f'data/raw/fred/{r["symbol"]}.csv')
    known={r['source_id'] for r in rows}
    for folder in ('fred','nq'):
        for p in sorted((root/('data/raw/'+folder)).glob('*.csv')):
            if p.stem not in known:
                add(p.stem,'FRED_CURRENT_FINAL','NOT_PIT_SAFE',False,'Observation date is not publication/receipt; current-final file lacks archived intraday vintages',str(p.relative_to(root)))
                known.add(p.stem)
    add('ALFRED_RELEASE_CALENDAR','ALFRED_DATE_VINTAGE','CONDITIONAL',False,'Revision dates/values and release notes exist; no certified per-event minute timestamps or historical system receipts','data/raw/alfred/release_calendar.csv')
    for p in sorted((root/'data/raw/alfred').glob('*_first_release.csv')):
        add(p.stem,'ALFRED_DATE_VINTAGE','CONDITIONAL',False,'First-vintage dates exist; exact series-specific publication timestamp/revision history not certified for minute replay',str(p.relative_to(root)))
    for key in ('VIX','VXN','DXY','GC','SI','CL','NG','NQ'):
        add(key+'_YAHOO_DAILY','MARKET_AUXILIARY','CONDITIONAL',False,'Completed daily close/receipt/adjustment lineage not certified per session; cannot use same-date intraday values',f'data/raw/yfinance/{key}_F_continuous_aux.csv' if key in ('GC','SI','CL','NG','NQ') else 'data/raw/yfinance/VIX_continuous_aux.csv' if key=='VIX' else 'data/raw/yfinance/DX-Y.NYB_continuous_aux.csv' if key=='DXY' else None)
    for key in ('NQ','GC','SI','CL','NG'):
        add(key+'_CFTC','CFTC','CONDITIONAL',False,'Rule-derived release_date is not certified exceptional release timestamp or archived report vintage', 'data/raw/cftc/tff/NQ_209742.csv' if key=='NQ' else None)
    for key,reason in [('EIA','Period is not release instant; historical vintage/timestamp coverage insufficient'),('NOAA_WEATHER','No original forecast issuance vintages'),('SEC_FUNDAMENTALS','Historical accepted timestamps and constituent lineage not supplied for this build'),('NEWS','Historical first-publication/receipt/revision log absent'),('ECONOMIC_EVENT_CALENDAR','Today-fetched calendar is not historical knowledge; no archived announced-at schedule revisions'),('FROZEN_31_INPUT_REGIME','Preserved frozen research; no certified intraday as-of inference archive'),('RUNTIME_CURRENT_FRED','Current ingestion success does not prove historical vintage availability'),('OPERATIONAL_REGIME','Current-final descriptive model is not archived historical inference'),('PART6_PART7_5D_10D','Frozen days-horizon models; not minute signals or verified per-minute live snapshots'),('BINANCE_QQQ_PROXY','Non-CME proxy and no archived minute availability')]:
        add(key,'OTHER','NOT_PIT_SAFE',False,reason)
    for row in rows:
        p=root/row['path'] if row['path'] else None
        if p and p.is_file() and p.suffix=='.csv':
            frame=pd.read_csv(p)
            column=next((x for x in ('date','as_of_date','observed_for') if x in frame),None)
            row['rows']=len(frame);row['columns']='|'.join(frame.columns)
            row['time_column']=column or '';row['missing_cells']=int(frame.isna().sum().sum())
            if column:
                dates=pd.to_datetime(frame[column],errors='coerce')
                row['observation_start']=str(dates.min());row['observation_end']=str(dates.max())
                row['invalid_dates']=int(dates.isna().sum());row['duplicate_observation_dates']=int(dates.duplicated().sum())
    return pd.DataFrame(rows)
