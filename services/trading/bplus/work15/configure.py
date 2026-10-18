"""Bind only an observed purple target ID. Never writes URL or credentials."""
import argparse,json
from pathlib import Path
from .workflow import build
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--purple-id',required=True);a.add_argument('--out',required=True);v=a.parse_args()
    if not v.purple_id.strip() or v.purple_id.startswith(('http:','https:')):raise ValueError('OBSERVED_PURPLE_WORKFLOW_ID_REQUIRED')
    s=build();s['id']=v.purple_id;s['notes'][0]['content']+=' 대상 workflow ID='+v.purple_id
    p=Path(v.out);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(s,ensure_ascii=False,indent=2)+'\n')
