"""Persistent-ledger research runner. No broker initialization or credentials."""
import argparse,json
from pathlib import Path
from .learning import run_study
from ..validation import HoldoutLedger
p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--manifest',required=True)
p.add_argument('--scope',choices=('REAL_PIT_REVIEWED','SYNTHETIC_QA_ONLY','EXPLORATORY_RETROSPECTIVE'),required=True)
p.add_argument('--ledger',required=True);p.add_argument('--output',required=True)
a=p.parse_args();rows=json.loads(Path(a.input).read_text());manifest=json.loads(Path(a.manifest).read_text())
report,models=run_study(rows,scope=a.scope,stage1_manifest=manifest,ledger=HoldoutLedger(a.ledger))
out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
for name,value in [('study_report.json',report),('models.json',models)]: (out/name).write_text(json.dumps(value,indent=2,allow_nan=False)+'\n')
print(json.dumps({'scope':a.scope,'report_hash':report['report_hash'],'real_model_adoptions':0,'execution_permitted':False}))
