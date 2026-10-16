"""Archived Axis1 candidates; no conversion of revised/current data into PIT proof."""
from pathlib import Path
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import json,math
import pandas as pd
from .importer import sha
from ..contract import DICTIONARY,timestamp
from ...validation import content_hash


def load_sources(root,release):
    root=Path(root);release=Path(release);records=[];inventory=[];dictionary={k:dict(v) for k,v in DICTIONARY.items()}
    def add(name,value,observed,available,path,basis,published=None,revision='ARCHIVED_CURRENT_VALUE',received=None):
        try:value=float(value)
        except (ValueError,TypeError):return
        if not math.isfinite(value):return
        records.append({'name':name,'value':float(value),'observation_time':observed,'observed_at':observed,'published_at':published,
                        'received_at':received,'available_at':available,'source':str(path.relative_to(root)) if path.is_relative_to(root) else path.name,
                        'source_hash':hashes[path],'revision':revision,'transform_version':'axis1.archive.bridge.v1','corrected_at':None,
                        'availability_basis':basis,'status':'RETROSPECTIVE_NOT_PIT_VERIFIED','role':'RETROSPECTIVE_NOT_PIT_VERIFIED'})
    hashes={}
    selected={
        'data/raw/fred/DGS2.csv':('treasury2y',1), 'data/raw/fred/DGS10.csv':('treasury10y',1),
        'data/raw/fred/DFII10.csv':('real_yield',1),'data/raw/fred/T10Y2Y.csv':('curve10y2y',1),
        'data/raw/fred/VIXCLS.csv':('vix',1),'data/raw/nq/VXNCLS.csv':('vxn',1),
        'data/raw/fred/BAMLH0A0HYM2.csv':('credit_spread',1),'data/raw/nq/WALCL.csv':('liquidity',8),
        'data/raw/yfinance/DX-Y.NYB_continuous_aux.csv':('dxy',1),
        'data/raw/yfinance/GC_F_continuous_aux.csv':('gold',1),'data/raw/yfinance/SI_F_continuous_aux.csv':('silver',1),
        'data/raw/yfinance/CL_F_continuous_aux.csv':('wti',1),'data/raw/yfinance/NG_F_continuous_aux.csv':('ng',1)}
    for rel,(name,lag) in selected.items():
        path=root/rel
        if not path.is_file():inventory.append({'path':rel,'status':'UNAVAILABLE','reason':'FILE_NOT_PRESENT'});continue
        df=pd.read_csv(path);hashes[path]=sha(path);rows=0
        for r in df.to_dict('records'):
            date=timestamp(str(r['date'])[:10]+'T00:00:00+00:00')
            if date.year!=2026:continue
            val=r.get('value',r.get('Close'));available=(date+timedelta(days=lag)).isoformat()
            if pd.isna(val):continue
            add(name,val,date.isoformat(),available,path,f'OBSERVATION_DATE_PLUS_{lag}D_HYPOTHESIS_UNKNOWN_PUBLICATION_AND_RECEIPT');rows+=1
        inventory.append({'path':rel,'feature':name,'rows':len(df),'events_2026':rows,'sha256':hashes[path],
                          'status':'RETROSPECTIVE_NOT_PIT_VERIFIED','reason':f'Final archive; +{lag} calendar day availability hypothesis, not certified release/receipt'})
    # True first releases with date-only evidence: never use on the release day.
    calendar=root/'data/raw/alfred/release_calendar.csv'
    if calendar.is_file():
        hashes[calendar]=sha(calendar);df=pd.read_csv(calendar)
        for series,g in df.groupby('series_id'):
            name='retrospective.first_release.'+series;dictionary[name]={'group':'macro','unit':'source_declared','max_age_seconds':70*86400,'version':'retrospective.v1'}
            count=0
            for r in g.to_dict('records'):
                if str(r['date'])[:4]!='2026' or str(r['is_true_first_release']).lower()!='true' or pd.isna(r['first_release_date']):continue
                published=timestamp(str(r['first_release_date'])[:10]+'T00:00:00+00:00')
                add(name,r['first_release_value'],str(r['date'])[:10]+'T00:00:00+00:00',(published+timedelta(days=1)).isoformat(),calendar,
                    'ALFRED_TRUE_FIRST_RELEASE_DATE_PLUS_1D_NOT_EXACT_RELEASE_OR_RECEIPT',revision=str(r['first_release_date']))
                count+=1
            inventory.append({'path':str(calendar.relative_to(root)),'feature':name,'events_2026':count,'sha256':hashes[calendar],
                              'status':'CONDITIONAL_FIRST_RELEASE_DATE_ONLY','reason':'True first-release filter; prior-day whole release date; no historical receiver log'})
    # Reuse exact published CPI vintages and the existing period-aware join policy.
    path=release/'axis1_feature_events.csv'
    if path.is_file():
        hashes[path]=sha(path);df=pd.read_csv(path)
        for r in df.to_dict('records'):
            name='retrospective.'+r['feature_id'];dictionary[name]={'group':'macro','unit':'index','max_age_seconds':70*86400,'version':'retrospective.v1'}
            add(name,r['value'],r['observed_for']+'T00:00:00+00:00',r['available_at_utc'],path,
                'OFFICIAL_PUBLICATION_PLUS_60S_NOT_MEASURED_RECEIPT',r['published_at_utc'],r['vintage_id'])
        inventory.append({'path':str(path),'features':sorted(set('retrospective.'+s for s in df.feature_id)), 'rows':len(df),'sha256':hashes[path],
                          'status':'PUBLICATION_PIT_CONDITIONAL_PRICE_AND_RECEIPT','reason':'Original official CPI bitemporal records retained; not a surprise/consensus'})
    # CFTC has a rule-derived date, not an observed first-publication timestamp.
    path=root/'data/raw/cftc/tff/NQ_209742.csv'
    if path.is_file():
        hashes[path]=sha(path);df=pd.read_csv(path);name='retrospective.cftc_leveraged_net_ratio'
        dictionary[name]={'group':'macro','unit':'fraction_of_open_interest','max_age_seconds':15*86400,'version':'retrospective.v1'};count=0
        for r in df.to_dict('records'):
            if str(r.get('as_of_date',''))[:4]!='2026' or pd.isna(r.get('release_date')):continue
            oi=float(r['Open_Interest_All']);value=(float(r['Lev_Money_Positions_Long_All'])-float(r['Lev_Money_Positions_Short_All']))/oi if oi>0 else float('nan')
            date=timestamp(str(r['release_date'])[:10]+'T00:00:00+00:00')
            add(name,value,str(r['as_of_date'])[:10]+'T00:00:00+00:00',(date+timedelta(days=3)).isoformat(),path,'CFTC_RULE_RELEASE_PLUS_3D_NOT_VERIFIED_HOLIDAY_TIME');count+=1
        inventory.append({'path':str(path.relative_to(root)),'feature':name,'events_2026':count,'sha256':hashes[path],'status':'RULE_ONLY_RETROSPECTIVE','reason':'Tuesday observation not available on Tuesday; conservative rule delay, holidays unverified'})
    eligibility=release/'axis1_source_eligibility.csv'
    original=pd.read_csv(eligibility).fillna('').to_dict('records') if eligibility.is_file() else []
    chosen={r['path'] for r in inventory}
    for row in original:
        row['retrospective_status']='CANDIDATE_ADAPTER_PRESENT' if row['path'] in chosen or row['source_id'].startswith('BLS_CPI') else 'NOT_SELECTED'
        row['retrospective_reason']='See archive source matrix' if row['retrospective_status']=='CANDIDATE_ADAPTER_PRESENT' else 'No independent intraday availability/receipt or frozen forecast horizon incompatible; final monthly values not substituted for first release'
    return records,dictionary,inventory,original

class AsOfArchive:
    def __init__(self,records,dictionary):
        self.records=sorted(records,key=lambda r:(timestamp(r['available_at']),r['name'],timestamp(r['observation_time']),r['revision']));self.dictionary=dictionary;self.i=0;self.state={};self.last=None
    def at(self,decision):
        now=timestamp(decision)
        if self.last and now<self.last:raise ValueError('ASOF_CURSOR_MUST_ADVANCE')
        self.last=now
        while self.i<len(self.records) and timestamp(self.records[self.i]['available_at'])<=now:
            r=self.records[self.i];self.state.setdefault(r['name'],{})[r['observation_time']]=r;self.i+=1
        result={}
        for name,periods in self.state.items():
            r=periods[max(periods)];age=(now-timestamp(r['available_at'])).total_seconds()
            if age<=self.dictionary[name]['max_age_seconds'] and (r['published_at'] is None or timestamp(r['published_at'])<=now):result[name]=r
        return result
