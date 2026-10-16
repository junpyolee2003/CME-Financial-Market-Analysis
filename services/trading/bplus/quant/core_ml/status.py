"""Sanitized read-only development results, independent from historic holdout UI."""
import json
from pathlib import Path

def status():
    out=dict(version='core_ml.status.v1',scope='EXPLORATORY_RETROSPECTIVE',status='NOT_RUN',execution_permitted=False,
        approved_models=0,pit_certified=False,new_final_holdout='NEW_FINAL_HOLDOUT_UNAVAILABLE',old_966_reused=False,
        models_trained=0,comparisons=[],blockers=['NO_VERIFIED_NQ_CONTINUOUS','NO_NEWS_ARCHIVE','NO_NEW_UNSEEN_FINAL','STAGE1_PIT_BLOCKED'])
    p=Path(__file__).resolve().parents[5]/'docs/competition2026/core_ml_a_summary.json'
    if p.is_file():
        try:
            r=json.loads(p.read_text())
            from .portable import core_digest
            if core_digest({k:v for k,v in r.items() if k!='summary_hash'})!=r['summary_hash']:raise ValueError('SUMMARY_HASH')
            if r['execution_permitted'] is not False or r['approved_models']!=0 or r['old_966_reused'] is not False:raise ValueError('RESEARCH_BOUNDARY')
            out.update(r)
        except (ValueError,KeyError,OSError):out['status']='INVALID_SUMMARY'
    return out
