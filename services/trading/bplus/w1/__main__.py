"""Finite offline W1 commands. No network, broker account or activation mode."""
import argparse
import json
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    verify=sub.add_parser('verify-package');verify.add_argument('--zip',type=Path,required=True);verify.add_argument('--out',type=Path,required=True)
    audit=sub.add_parser('audit');audit.add_argument('--package-root',type=Path,required=True)
    audit.add_argument('--source-hash',default='ce2abc14dc4abb96b4ed2563f7b4f9973707bdb309757f1da8ad13683287193f')
    for name in ('replay','study'):
        child=sub.add_parser(name);child.add_argument('--study',type=Path,required=True)
        child.add_argument('--archive',type=Path,required=True);child.add_argument('--out',type=Path,required=True)
        if name=='replay':child.add_argument('--limit',type=int)
    qa=sub.add_parser('qa');qa.add_argument('--out',type=Path,required=True)
    sub.add_parser('status')
    a=p.parse_args()
    if a.command=='verify-package':
        from .package import load_r1_package
        result=load_r1_package(a.zip,a.out)
    elif a.command=='audit':
        from .data import audit_r1_inputs
        result=audit_r1_inputs(a.package_root,source_hash=a.source_hash)
    elif a.command=='replay':
        from .replay import run
        result=run(a.study,a.archive,a.out,limit=a.limit)
    elif a.command=='study':
        from .research import run
        result=run(a.study,a.archive,a.out)
    elif a.command=='qa':
        from .qa import run_qa
        result=run_qa(a.out)
    else:
        from .status import status
        result=status()
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=='__main__':main()
