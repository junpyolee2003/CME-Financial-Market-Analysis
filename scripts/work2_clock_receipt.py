"""Incremental read-only review of accepted MNQ rows, not a recollection/attestation."""
import argparse,csv,gzip,hashlib,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.clock_alignment import hypothesis_close,compare_exports
from services.trading.bplus.evidence.asof import utc,digest


def review(path,nq_path=None):
    raw=Path(path).read_bytes()
    with gzip.open(path,'rt',newline='') as f:rows=list(csv.DictReader(f))
    mismatches=0;late=0;cells=0;future=0;records=[]
    for row in rows:
        t=hypothesis_close(row['local_close_label'])
        mismatches+=t!=utc(row['decision_time_utc'])
        late+=utc(row['price_received_at_utc'])>t
        if row['contract']!='MNQZ26':raise ValueError('FROZEN_MNQ_CONTRACT_REQUIRED')
        records.append({'symbol':row['contract'],'provider_local_label':row['local_close_label'],
                        'close':row['close'],'source_received_at_utc':row['price_received_at_utc'],'quarantined':False})
        for name,value in row.items():
            if name.startswith('axis1__') and name.endswith('__available_at_utc') and value:
                cells+=1;future+=utc(value)>t
    nq=json.loads(Path(nq_path).read_text()) if nq_path else None
    result={'version':'work2.incremental.clock.review.v1','input_sha256':hashlib.sha256(raw).hexdigest(),
      'mnq_rows':len(rows),'clock_hypothesis_mismatches':mismatches,'backfill_received_after_decision_rows':late,
      'macro_availability_cells':cells,'future_publication_buffer_joins':future,
      'clock_policy':'UNATTESTED_CHICAGO_END_LABEL_HYPOTHESIS',
      'historical_first_receipt_verified':False,'roll_chain_verified':False,'execution_permitted':False,
      'nq_work_received_rows':len(nq['records']) if nq else 0,
      'alignment':compare_exports(nq,{'symbol':'MNQZ26','records':records}) if nq else None,
      'alignment_status':'HYPOTHETICAL_JOIN_ONLY' if nq else 'BLOCKED_RAW_NQ_PAGE_NOT_TRANSFERRED',
      'source_access':'USER_VERIFIED_LOCAL_NQ_O3103_SUCCESS_NOT_DISPUTED'}
    return {**result,'receipt_hash':digest(result)}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--mnq',required=True);p.add_argument('--nq');p.add_argument('--out',required=True);a=p.parse_args()
    result=review(a.mnq,a.nq)
    with Path(a.out).open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(result,indent=2))
