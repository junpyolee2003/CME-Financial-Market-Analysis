"""Streaming hash-chain and completed-transaction verifier, no DB access."""
from collections import Counter
import argparse,json
from pathlib import Path
from ..validation import content_hash


def verify(path):
    previous='0'*64;seq=0;pending=set();phases=Counter();events=0;checkpoints=0;last_size=None;shrinks=[]
    with Path(path).open() as source:
        for line in source:
            r=json.loads(line);digest=r.pop('hash')
            if r['seq']!=seq+1 or r['previous']!=previous or content_hash(r)!=digest:raise ValueError('W3_AUDIT_CHAIN_INVALID')
            seq=r['seq'];previous=digest;phase=r['phase'];phases[phase]+=1
            tx=r.get('tx')
            if phase=='TX_BEGIN_REQUEST':
                if tx in pending:raise ValueError('W3_DUPLICATE_ACTIVE_TRANSACTION_ID')
                pending.add(tx)
            elif phase in ('TX_COMMITTED','TX_ERROR_OR_ROLLBACK'):
                if tx not in pending:raise ValueError('W3_UNMATCHED_TRANSACTION_TERMINAL')
                pending.remove(tx)
            if phase=='EVENT_SUCCESS':events+=1
            if phase=='CHECKPOINT_AFTER':
                if r['integrity']!=['ok'] or not r['consistent']:raise ValueError('W3_CHECKPOINT_FAILED')
                checkpoints+=1
            size=r.get('files',{}).get('main')
            if size:
                n=size['bytes']
                if last_size is not None and n<last_size:shrinks.append({'seq':seq,'before':last_size,'after':n})
                last_size=n
    return {'version':'w3.audit.verify.v1','records':seq,'tail_hash':previous,'phases':dict(phases),
        'unclosed_transactions':sorted(pending),'successful_events':events,'verified_checkpoints':checkpoints,
        'main_size_decreases':shrinks,'execution_permitted':False}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--audit',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    r=verify(a.audit);Path(a.out).write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
