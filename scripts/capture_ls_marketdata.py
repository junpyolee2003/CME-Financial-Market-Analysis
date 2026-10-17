"""Bounded read-only LS snapshot receipt, never a live minute/bar attestation."""
import argparse,json,os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.trading.ls_auth_probe import read_demo_credentials
from services.trading.bplus.evidence.ls_marketdata import probe


def main():
    p=argparse.ArgumentParser();p.add_argument('--symbol',choices=['NQZ26','MNQZ26'],required=True)
    p.add_argument('--env-file',default='.env');p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    key,secret=read_demo_credentials(a.env_file);r=probe(key,secret,a.symbol)
    r.update(capture_class='UNATTESTED_QUOTE_NOT_FORWARD_BAR',independent_oos_bars=0,account_access=False)
    # Exclusive, durable new receipt; never replace an earlier first-seen log.
    fd=os.open(a.out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:json.dump(r,f,indent=2,allow_nan=False);f.write('\n');f.flush();os.fsync(f.fileno())
    print(json.dumps(r))


if __name__=='__main__':main()
