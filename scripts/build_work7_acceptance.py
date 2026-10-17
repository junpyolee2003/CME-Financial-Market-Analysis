"""Build a separate policy ledger from actual local receipts; never edits v1."""
import argparse
import json
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.policy_acceptance import build


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('legacy','ls','junit','bounded-dir','out'):p.add_argument('--'+name,required=True)
    a=p.parse_args()
    r=build(json.loads(Path(a.legacy).read_text()),ls_receipt=a.ls,junit=a.junit,bounded_dir=a.bounded_dir)
    fd=os.open(a.out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:
        json.dump(r,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
    print(json.dumps({'accepted':r['accepted_total'],'denominator':r['current_denominator'],
                      'counts':r['counts'],'weighted_engineering_pct':r['weighted_engineering_pct']}))
