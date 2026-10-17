"""No accounts/network: target WSL ext4 soak, or explicit non-qualifying control."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.durability import soak

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--target',required=True);p.add_argument('--seconds',type=float,default=86400)
    p.add_argument('--interval',type=float,default=60);p.add_argument('--work-control',action='store_true');a=p.parse_args()
    r=soak(a.target,seconds=a.seconds,interval=a.interval,control=a.work_control)
    print(json.dumps(r,indent=2))
