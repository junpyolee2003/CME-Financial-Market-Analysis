"""Read-only R1 published evidence; never interrogates a market/broker account."""
import json
from pathlib import Path
from ..core_ml.portable import core_digest

def status():
    value={'version':'r1.status.v1','status':'NOT_RUN','scope':'EXPLORATORY_RETROSPECTIVE','execution_permitted':False,'approved_models':0,
        'actual_forward_rows':0,'forward_predictions':0,'matured_outcomes':0,'actual_nq_rows':0,'news_rows':0,'new_models':0,
        'old_966_used':False,'independent_final_rows':0,'comparisons':[],'blockers':['NO_AUTHORIZED_DATA_ONLY_FEED','NO_VERIFIED_NQ_VENDOR_EXPORT','NO_NEW_INDEPENDENT_OUTCOMES']}
    p=Path(__file__).resolve().parents[5]/'docs/competition2026/r1_summary.json'
    if p.is_file():
        try:
            r=json.loads(p.read_text())
            if core_digest({k:v for k,v in r.items() if k!='summary_hash'})!=r['summary_hash'] or r['execution_permitted'] is not False or r['approved_models']!=0 or r['old_966_used'] is not False:raise ValueError('INVALID_RESEARCH_SUMMARY')
            value.update(r)
        except (OSError,ValueError,KeyError):value['status']='INVALID_REPORT'
    return value
