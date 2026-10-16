"""python -m services.trading.bplus.quant.core_ml --archive DIR --out NEW_DIR"""
import argparse,gzip,json,hashlib
from pathlib import Path
from .study import run
from .forward import ForwardLedger

def main():
    p=argparse.ArgumentParser(__doc__);p.add_argument('--archive',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();source=a.archive
    with gzip.open(source/'research_rows.jsonl.gz','rt') as f:rows=[json.loads(line) for line in f]
    manifest=json.loads((source/'data_manifest.json').read_text());dictionary=json.loads((source/'feature_dictionary.json').read_text())
    old=json.loads((source/'study_report.json').read_text())
    report,models,dev,plan=run(rows,dictionary,manifest,old,a.out)
    first=models[sorted(models)[0]];ledger=ForwardLedger(a.out/'forward.sqlite3');ledger.freeze(first,plan)
    (a.out/'forward_status.json').write_text(json.dumps(ledger.status(),indent=2)+'\n')
    hashes={str(p.relative_to(a.out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(a.out.rglob('*')) if p.is_file()}
    (a.out/'artifact_hashes.json').write_text(json.dumps(hashes,indent=2)+'\n')
    print(json.dumps({'status':report['status'],'models':len(models),'report_hash':report['report_hash']}))
if __name__=='__main__':main()
