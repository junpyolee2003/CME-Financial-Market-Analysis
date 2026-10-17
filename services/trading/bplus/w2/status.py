"""Public local engineering telemetry, never cloud/account entitlement probing."""
import json
from pathlib import Path
from ..validation import content_hash
from .contracts import CLOUD_STATE


def status(path=None):
    result=dict(version='w2.status.v1',status='NOT_RUN',cloud_status=CLOUD_STATE,
                cloud_deployed=False,hosted_native_verified=False,
                architecture_decision='PENDING_HOST_VALIDATION',
                execution_permitted=False,approved_models=0,
                actual_forward_rows=0,actual_nq_rows=0,actual_news_rows=0,
                independent_final_rows=0,account_requests=0,external_orders=0)
    path=Path(path) if path else Path(__file__).resolve().parents[4]/'docs/competition2026/w2_summary.json'
    if path.is_file():
        try:
            evidence=json.loads(path.read_text())
            if content_hash({k:v for k,v in evidence.items() if k!='summary_hash'})!=evidence['summary_hash']:
                raise ValueError('W2_EVIDENCE_HASH')
            if evidence.get('execution_permitted') is not False or evidence.get('approved_models')!=0:
                raise ValueError('W2_RELEASE_NOT_AVAILABLE')
            if evidence.get('cloud_status')!=CLOUD_STATE or evidence.get('cloud_deployed') is not False or evidence.get('hosted_native_verified') is not False:
                raise ValueError('W2_HOSTING_ENTITLEMENT_UNVERIFIED')
            result.update(evidence)
        except (OSError,ValueError,TypeError,KeyError):result['status']='INVALID_REPORT'
    return result
