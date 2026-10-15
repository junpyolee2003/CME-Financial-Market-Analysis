"""Current NQ context assembled from independently refreshed sources.

A missing pillar does not discard other evidence; no core macro/price coverage
means no market conclusion. Rejected experimental forecasts are never served.
"""
from datetime import datetime, timezone
import json
from math import isfinite
from pathlib import Path
from services.runtime.clocks import clocks, utc, available
from services.runtime.reduced_macro import reduced_macro_context
from services.runtime.store import RuntimeStateStore
from .news import state as news_state

ROOT=Path(__file__).resolve().parents[2]
RATE_IDS=('DFII10','DGS2','DGS5','DGS10','T10Y2Y','T10YIE','BAMLH0A0HYM2','WALCL','M2SL')


def _age(record, now, max_days=12, poll_hours=48):
    c=clocks(record);poll=utc(c['last_successful_update'])
    try:day=datetime.fromisoformat(str(c['observed_at'])[:10]).date()
    except ValueError:return False,c
    ok=poll is not None and 0<=(now-poll).total_seconds()<=poll_hours*3600 and 0<=(now.date()-day).days<=max_days
    return ok,c


def event_risk(store, now):
    from services.calendar.service import calendar_payload
    # API's schedule state is the same file-backed store selected by env.
    try:
        value=calendar_payload(asset='NQ')
        sources=value['source_statuses']
        relevant=[s for s in sources if s.get('status') in ('VERIFIED_FUTURE_SCHEDULE','VERIFIED_NO_FUTURE_SCHEDULE')]
        risk=[]
        for e in value['events']:
            stamp=utc(e.get('scheduled_at'))
            if stamp and abs((stamp-now).total_seconds())<=86400 and e.get('importance')=='HIGH':risk.append(e)
        # Never infer all-source coverage from a single successful calendar.
        complete=bool(sources) and len(relevant)==len(sources)
        for s in relevant:
            collected=utc(s.get('last_successful_update'))
            complete=complete and collected is not None and 0<=(now-collected).total_seconds()<=7200
        return {'status':'HIGH_EVENT_WINDOW' if risk else 'NO_HIGH_EVENT_IN_VERIFIED_WINDOW' if complete else 'UNKNOWN_INCOMPLETE_COVERAGE',
                'events':risk,'sources':sources,'coverage_complete':bool(complete),'trade_permission':False}
    except Exception as exc:
        return {'status':'UNKNOWN_CALENDAR_UNAVAILABLE','events':[],'coverage_complete':False,'error_type':type(exc).__name__,'trade_permission':False}


def analyze(store=None, now=None):
    store=store or RuntimeStateStore();now=now or datetime.now(timezone.utc)
    macro=reduced_macro_context(store=store,now=now)
    rates=[]
    for key in RATE_IDS:
        record=store.read('fred',key) or {}
        valid,clock=_age(record,now,max_days=75 if key=='M2SL' else 21 if key=='WALCL' else 12)
        rows=[r for r in record.get('observations',[]) if isinstance(r,dict) and available(r,now)]
        finite=[]
        for r in rows:
            try:
                v=float(r['value']);day=datetime.fromisoformat(r['observation_date'][:10]).date()
                if isfinite(v) and day<=now.date():finite.append((day,v))
            except (ValueError,KeyError,TypeError):continue
        finite.sort()
        valid=valid and record.get('source_role')=='CURRENT_OPERATIONAL_OFFICIAL' and len(finite)>0
        if finite:
            maximum=75 if key=='M2SL' else 21 if key=='WALCL' else 12
            valid=valid and 0<=(now.date()-finite[-1][0]).days<=maximum
        rates.append({'dataset_id':key,'status':'CURRENT_DESCRIPTIVE' if valid else 'UNAVAILABLE_OR_STALE',
                      'value':finite[-1][1] if valid else None,'clocks':clock,'pit_historical_verified':False})
    markets=[]
    for key in ('NQ','VIX','VXN','GC','SI','CL','NG','DXY'):
        r=store.read('market',key+'_AUTO_AUX') or {}
        valid,clock=_age(r,now,max_days=5,poll_hours=24)
        bars=[]
        for row in r.get('bars',[]):
            if not isinstance(row,dict):continue
            stamp=utc(row.get('event_time'))
            try:value=float(row['close'])
            except (KeyError,ValueError,TypeError):continue
            # Exclude today's unfinished daily candle, and invalid prices.
            if stamp and stamp.date()<now.date() and value>0 and isfinite(value):bars.append((stamp,value))
        bars=sorted(dict(bars).items())
        valid=valid and r.get('source_role')=='AUXILIARY_CONTINUOUS_MARKET_CONTEXT' and len(bars)>=21
        if bars:valid=valid and 0<=(now.date()-bars[-1][0].date()).days<=5
        momentum=bars[-1][1]/bars[-21][1]-1 if valid else None
        markets.append({'asset':key,'status':'CURRENT_AUXILIARY' if valid else 'UNAVAILABLE_OR_STALE',
                        'observed_at':bars[-1][0].isoformat() if bars else None,'clocks':clock,
                        'momentum_20_sessions':momentum,'price_source_role':'YAHOO_CONTINUOUS_OR_INDEX_AUXILIARY',
                        'actual_contract':False,'realtime_claim':False})
    report_path=ROOT/'analysis/operational/nq_v1/validation.json'
    try:validation=json.loads(report_path.read_text())
    except (ValueError,OSError):validation={'adopted':False,'rejection_reasons':['VALIDATION_REPORT_UNAVAILABLE']}
    # Current descriptive evidence survives an excluded candidate; it does not
    # become a directional forecast, calibrated probability, or trade decision.
    core=macro['status']=='REDUCED_DESCRIPTIVE_AVAILABLE' and markets[0]['status']=='CURRENT_AUXILIARY'
    news=news_state(store,now)
    context=[]
    for provider in ('eia','cftc','noaa','sec'):
        records=store.list_provider(provider)
        context.append({'provider':provider,'records':len(records),'datasets':[{'dataset_id':r.get('dataset_id'),
            'clocks':clocks(r),'metrics':r.get('metrics'), 'status':'COLLECTED_REQUIRES_SOURCE_SPECIFIC_FRESHNESS'} for r in records]})
    return {'schema_version':'1.0','model_id':'nq_operational_context_v1','computed_at':now.isoformat(),
            'status':'DESCRIPTIVE_CONTEXT_AVAILABLE' if core else 'INSUFFICIENT_CORE_INPUTS',
            'market_conclusion':None,'forecast_return':None,'forecast_probability':None,'confidence':None,
            'macro':macro,'rates_liquidity_credit':rates,'markets':markets,'fundamentals_context':context,
            'event_risk':event_risk(store,now),'news':news,
            'validation':{k:v for k,v in validation.items() if k!='research_parameters_only'},
            'execution_permitted':False,'actual_contract':False,'realtime_claim':False,
            'frozen_research_modified':False,'limitations':['Current final-vintage macro context has no historical PIT claim.',
              'SEC facts are current-universe context; historical constituent survivorship not validated.',
              'Cross-asset changes and news routing are context, not causal NQ return coefficients.',
              'CME NQ/MNQ contract-entitled history and exact publication clocks remain required for promotion.']}


def refresh(store=None):
    store=store or RuntimeStateStore()
    try:
        payload=analyze(store)
        store.write('axis1','NQ_OPERATIONAL_CONTEXT',payload)
        return {'status':payload['status'],'computed_at':payload['computed_at']}
    except Exception as exc:
        # Keep successful collection intact while surfacing derived failure.
        result={'status':'FAILED','error_type':type(exc).__name__,'computed_at':datetime.now(timezone.utc).isoformat()}
        store.write('health','AXIS1_DERIVED',result)
        return result
