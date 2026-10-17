"""Read-only published engineering receipts; no runtime DB or account probing."""
import json
from pathlib import Path
from ..validation import content_hash


def status(path=None):
    result=dict(version='w1.status.v1',status='NOT_RUN',execution_permitted=False,
        approved_models=0,actual_forward_rows=0,actual_nq_rows=0,actual_news_rows=0,
        independent_final_rows=0,engineering_gates={},blockers=['PUBLISHED_W1_EVIDENCE_UNAVAILABLE'])
    path=Path(path) if path else Path(__file__).resolve().parents[4]/'docs/competition2026/w1_summary.json'
    if path.is_file():
        try:
            evidence=json.loads(path.read_text())
            if content_hash({k:v for k,v in evidence.items() if k!='summary_hash'})!=evidence['summary_hash']:
                raise ValueError('W1_SUMMARY_HASH')
            if evidence.get('execution_permitted') is not False or evidence.get('approved_models')!=0:
                raise ValueError('W1_SUMMARY_RELEASE_LOCK')
            result.update(evidence)
        except (OSError,ValueError,KeyError,TypeError):result['status']='INVALID_REPORT'
    return result
