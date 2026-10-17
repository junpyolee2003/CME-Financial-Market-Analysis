"""Scope-aware official calendar evidence. Never infer a provider clock/chain.

Settlement calendars and BrokerTec holidays cannot certify NQ/MNQ Globex
trading sessions. A customary exchange roll is not an observed vendor roll.
"""
from datetime import date,datetime,timezone
from html import unescape
from zoneinfo import ZoneInfo
import re


def equity_roll_rows(html):
    result=[]
    for raw in re.findall(r'<tr\b[^>]*>(.*?)</tr>',html,re.I|re.S):
        text=' '.join(unescape(re.sub('<[^>]+>',' ',raw)).split())
        m=re.fullmatch(r'(\d{4}) (\d{1,2}) (\d{1,2}/\d{1,2}) (\d{1,2}/\d{1,2}) (\d{1,2}/\d{1,2}) (\d{1,2}/\d{1,2})',text)
        if not m:continue
        year,month=int(m[1]),int(m[2])
        def iso(s):return datetime.strptime(f'{year}/{s}','%Y/%m/%d').date().isoformat()
        row={'year':year,'contract_month':month,'expiry_date':iso(m[3]),'customary_roll_date':iso(m[4]),
          'provider_chain_observed':False,'continuous_nq_verified':False}
        if not date.fromisoformat(row['customary_roll_date'])<date.fromisoformat(row['expiry_date']):raise ValueError('ROLL_AFTER_EXPIRY')
        result.append(row)
    if not result or len({(r['year'],r['contract_month']) for r in result})!=len(result):raise ValueError('UNAMBIGUOUS_EXCHANGE_ROLL_TABLE_REQUIRED')
    return result


def session_evidence_eligible(evidence,*,contract,session_date):
    """Predicate for evidence scope only; no authenticity inference from flags."""
    return (evidence.get('kind')=='PRODUCT_DATED_TRADING_SESSION'
      and evidence.get('venue')=='CME_GLOBEX' and contract in evidence.get('contracts',[])
      and session_date in evidence.get('session_dates',[]) and evidence.get('official_source_verified') is True
      and evidence.get('provider_clock_attested') is True and evidence.get('conflicting_rules_resolved') is True)


def chicago_dst_examples():
    zone=ZoneInfo('America/Chicago');rows=[]
    for day in ('2026-03-06','2026-03-09','2026-10-30','2026-11-02'):
        local=datetime.fromisoformat(day+'T16:00:00').replace(tzinfo=zone)
        rows.append({'local_label':local.isoformat(),'utc':local.astimezone(timezone.utc).isoformat(),
          'role':'TZDATABASE_COMPUTATION_NOT_LS_TIME_ATTESTATION'})
    return rows
