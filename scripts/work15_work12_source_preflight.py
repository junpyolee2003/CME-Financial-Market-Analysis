"""Read-only Work12 source discovery for the final MNQ model workstream.

Check the existing Work12 content hashes. Never copy datasets into GitHub,
never touch frozen model releases or Work15 execution state.
"""
from __future__ import annotations
import argparse,hashlib,json,os
from pathlib import Path

NEEDED=('market/nq_1min_2022_2025.csv','market/daily_1.csv','market/daily_2.csv','market/daily_3.csv')
def audit(root='.',manifest='docs/competition2026/work12/data_manifest.json'):
    base=Path(root).resolve()
    declared={r['path']:r for r in json.loads((base/manifest).read_text())['files']}
    prefixes=(base,base/'data',base/'data/raw',base/'data/work12',base/'data/runtime/competition2026',base/'Work12_MNQ_All_Available_Data_2026-10-18')
    rows=[]
    for logical in NEEDED:
        spec=declared[logical]; name=Path(logical).name
        paths=[base/logical,*(p/logical for p in prefixes),*(p/name for p in prefixes)]
        seen=set();found=None;errors=[]
        for candidate in paths:
            if str(candidate) in seen:continue
            seen.add(str(candidate))
            if not candidate.is_file():continue
            if candidate.stat().st_size!=spec['bytes']:
                errors.append('SIZE_MISMATCH:'+str(candidate));continue
            with candidate.open('rb') as stream:
                digest=hashlib.file_digest(stream,'sha256').hexdigest()
            if digest==spec['sha256']:
                found=str(candidate);break
            errors.append('HASH_MISMATCH:'+str(candidate))
        rows.append({'file':logical,'verified':bool(found),
                     'path':found,'expected_bytes':spec['bytes'],
                     'errors':errors[:3]})
    return {'status':'SOURCE_READY' if all(x['verified'] for x in rows) else 'SOURCE_FILES_NOT_LOCATED',
            'files':rows,'retraining_started':False,
            'frozen_models_untouched':True,'execution_permitted':False}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--root',default='.')
    a=ap.parse_args()
    print(json.dumps(audit(a.root),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
