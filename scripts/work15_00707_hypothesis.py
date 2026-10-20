"""Offline, reversible 00707-as-empty hypothesis, never an order/flat signal.

Compares policy outcomes for the operator-observed response metadata. No SDK,
network, credentials, locks, DB writes, or service restarts. This is NOT
authoritative broker evidence and cannot be consumed by the trading runtime.
"""
from __future__ import annotations
import argparse
import json

EXPECTED=('CIDBQ01500','CIDBQ01800','CIDBQ02400')

def assess(data):
    trs=data.get('tr_results',data)
    output={}
    for tr in EXPECTED:
        entry=trs.get(tr,{})
        status=entry.get('http_status')
        code=str(entry.get('response_code',''))
        rows=entry.get('rows')
        pages=entry.get('pages')
        hypothesis=(status==200 and code=='00707' and rows==0 and pages==1)
        output[tr]={
            'actual_verified':bool(entry.get('verified',False)),
            'hypothetical_empty_if_00707_means_no_records':hypothesis,
            'authoritative_flat_evidence':False,
            'reason':'UNVERIFIED_BROKER_BUSINESS_CODE' if hypothesis else 'NOT_00707_EMPTY_PATTERN',
        }
    return {'mode':'OFFLINE_HYPOTHESIS_ONLY','orders_enabled':False,
            'tc_ack_independently_verified':False,'per_tr':output}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--input-json',help='Read sanitized broker status JSON from disk; no secrets')
    a=p.parse_args()
    if a.input_json:
        from pathlib import Path
        data=json.loads(Path(a.input_json).read_text())
    else:
        data={'tr_results':{k:dict(http_status=200,response_code='00707',
                                   rows=0,pages=1,verified=False) for k in EXPECTED}}
    print(json.dumps(assess(data),ensure_ascii=False,indent=2))
    print('OFFLINE_ONLY; NO_LOGIN; NO_ORDERS; NO_LOCK_CHANGE')

if __name__=='__main__':main()
