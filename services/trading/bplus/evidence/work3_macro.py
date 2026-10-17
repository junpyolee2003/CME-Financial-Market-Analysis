"""Deterministic official-release vintage facts; never forecast probabilities.

Publication-history inspection and measured-receipt features are different
contracts. A newly recovered old release cannot become a past system receipt.
"""
from datetime import datetime,timezone
from fractions import Fraction
from html import unescape
from zoneinfo import ZoneInfo
import re
from .asof import utc,digest

MONTHS={datetime(2000,i,1).strftime('%B'):i for i in range(1,13)}
VERSION='work3.official.macro.vintage.v1'


def _fact(feature,value,observed,receipt,*,prior=None):
    pub=receipt['published_at_utc'];received=receipt['received_at_utc']
    if utc(received)<utc(pub):raise ValueError('MACRO_RECEIPT_PRECEDES_PUBLICATION')
    return {'feature_id':feature,'value':value,'observed_for':observed,'published_at_utc':pub,
      'source_received_at_utc':received,'available_at_utc':max(utc(pub),utc(received)).isoformat(),
      'vintage_id':receipt['vintage_id'],'source_id':receipt['id'],'evidence_sha256':receipt['body_sha256'],
      'prior_reported_value':prior,'consensus':None,'surprise':None,'first_live_receipt_verified':False,
      'source_role':'OFFICIAL_RELEASE_RECOVERED_AFTER_PUBLICATION','transform_version':VERSION,
      'pit_verified':False,'execution_permitted':False}


def nfp_facts(text,receipt):
    pre=re.search(r'<pre\b[^>]*>(.*?)</pre>',text,re.I|re.S)
    if pre is None:raise ValueError('EXPLICIT_BLS_RELEASE_TEXT_REQUIRED')
    body=unescape(re.sub('<[^>]+>',' ',pre.group(1)));body=' '.join(body.split())
    title=re.search(r'THE EMPLOYMENT SITUATION\s*[-–]\s*([A-Z]+)\s+(\d{4})',body)
    if title is None:raise ValueError('EXPLICIT_BLS_OBSERVATION_PERIOD_REQUIRED')
    month=MONTHS[title[1].title()];year=int(title[2]);observed=f'{year}-{month:02d}-01'
    actual=set()
    for pattern in (r'Total nonfarm payroll employment (increased|rose|decreased|declined) by ([\d,]+) in '+title[1].title(),
                    r'(?:Both n|N)onfarm payroll employment \(([+-]?[\d,]+)\)',
                    r'Total nonfarm payroll employment changed little in '+title[1].title()+r' \(([+-]?[\d,]+)\)'):
        for match in re.finditer(pattern,body):
            if len(match.groups())==2:actual.add(int(match[2].replace(',',''))*(-1 if match[1] in ('decreased','declined') else 1))
            else:actual.add(int(match[1].replace(',','')))
    if len(actual)!=1:raise ValueError('AMBIGUOUS_NFP_CURRENT_VALUE_NO_IMPUTATION')
    facts=[_fact('NFP_PAYROLL_CHANGE_PERSONS',actual.pop(),observed,receipt)]
    pattern=r'change (?:in total nonfarm payroll employment )?for (\w+) was revised (up|down) by ([\d,]+), from ([+-]?[\d,]+) to ([+-]?[\d,]+)'
    for m in re.finditer(pattern,body):
        obsmonth=MONTHS[m[1]];obsyear=year-(obsmonth>month)
        amount,before,after=[int(m[i].replace(',','')) for i in (3,4,5)]
        if after-before!=amount*(1 if m[2]=='up' else -1):raise ValueError('BLS_REVISION_ARITHMETIC_CONFLICT')
        facts.append(_fact('NFP_PAYROLL_CHANGE_PERSONS',after,f'{obsyear}-{obsmonth:02d}-01',receipt,prior=before))
    return facts


def fomc_facts(text,receipt):
    date=re.search(r'class="article__time">([^<]+)',text);clock=re.search(r'For release at (\d+:\d{2}) ([ap])\.m\. (EDT|EST)',text)
    if date is None or clock is None:raise ValueError('EXPLICIT_FOMC_DATELINE_REQUIRED')
    local=datetime.strptime(date[1]+' '+clock[1]+' '+clock[2].upper()+'M','%B %d, %Y %I:%M %p').replace(tzinfo=ZoneInfo('America/New_York'))
    if local.tzname()!=clock[3]:raise ValueError('FOMC_RELEASE_ZONE_CONFLICT')
    receipt={**receipt,'published_at_utc':local.astimezone(timezone.utc).isoformat(),'vintage_id':local.date().isoformat()+'_FOMC_STATEMENT'}
    body=' '.join(unescape(re.sub('<[^>]+>',' ',text)).split())
    bounds=re.findall(r'target range for the federal funds rate.{0,100}?\bto (\d+(?:-\d/\d)?) to (\d+(?:-\d/\d)?) percent',body)
    if len(set(bounds))!=1:raise ValueError('EXPLICIT_FOMC_TARGET_RANGE_REQUIRED')
    def percent(s):
        parts=s.split('-');return float(int(parts[0])+(Fraction(parts[1]) if len(parts)==2 else 0))
    lower,upper=map(percent,bounds[0])
    if not 0<=lower<=upper<=30:raise ValueError('INVALID_FOMC_TARGET_RANGE')
    return [_fact('FOMC_TARGET_'+name+'_PCT',value,local.date().isoformat(),receipt) for name,value in [('LOWER',lower),('UPPER',upper)]]


def snapshot_facts(facts,decision,*,mode='STRICT_RECEIPT'):
    if mode not in ('STRICT_RECEIPT','PUBLICATION_HISTORY_ONLY'):raise ValueError('EXPLICIT_MACRO_MODE_REQUIRED')
    now=utc(decision);state={}
    for f in facts:
        if mode=='STRICT_RECEIPT' and not (f['first_live_receipt_verified'] is True and f['pit_verified'] is True):continue
        eligible=utc(f['published_at_utc'] if mode=='PUBLICATION_HISTORY_ONLY' else f['available_at_utc'])<=now
        if not eligible:continue
        key=(f['feature_id'],f['observed_for']);previous=state.get(key)
        if previous and previous['published_at_utc']==f['published_at_utc'] and previous['value']!=f['value']:raise ValueError('CONFLICTING_MACRO_VINTAGE')
        if previous is None or utc(f['published_at_utc'])>utc(previous['published_at_utc']):state[key]=f
    result={'decision_time_utc':decision,'mode':mode,'facts':[state[k] for k in sorted(state)],
      'operational_pit_approved':False,'execution_permitted':False}
    return {**result,'snapshot_hash':digest(result)}
