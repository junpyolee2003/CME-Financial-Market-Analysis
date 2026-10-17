"""Same-expiry comparison of locally captured exports under an explicit hypothesis."""
import argparse,hashlib,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.asof import digest
from services.trading.bplus.evidence.clock_alignment import compare_exports


def read_export(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>64*1024*1024:raise ValueError('BOUNDED_LOCAL_CAPTURE_REQUIRED')
    raw=path.read_bytes();p=json.loads(raw)
    if p.get('version')!='work2.ls.chart.archive.v1' or p.get('data_hash')!=digest(p.get('records')) or p.get('execution_permitted') is not False:raise ValueError('CAPTURE_SCHEMA_HASH_OR_LOCK_MISMATCH')
    return p,hashlib.sha256(raw).hexdigest()


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--nq',required=True);p.add_argument('--mnq',required=True)
    p.add_argument('--zone-hypothesis',default='America/Chicago');p.add_argument('--label-hypothesis',choices=('START','END'),default='END')
    p.add_argument('--out',required=True);a=p.parse_args();nq,nqh=read_export(a.nq);mnq,mnqh=read_export(a.mnq)
    result=compare_exports(nq,mnq,zone=a.zone_hypothesis,bar_label=a.label_hypothesis)
    result['input_sha256']={'nq':nqh,'mnq':mnqh};result.pop('alignment_hash');result['alignment_hash']=digest(result)
    with Path(a.out).open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps({k:v for k,v in result.items() if k!='rows'},indent=2))
