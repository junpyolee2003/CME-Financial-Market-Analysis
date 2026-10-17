"""Read an already authorized local Gold bridge JSONL; never connect to Telegram."""
import argparse,csv,gzip,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.news_reactions import analyze

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--gold');p.add_argument('--mnq',required=True)
    p.add_argument('--asof',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    with gzip.open(a.mnq,'rt',newline='') as f:prices=list(csv.DictReader(f))
    result=analyze(a.gold,prices,asof=a.asof)
    with Path(a.out).open('x') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps({k:v for k,v in result.items() if k!='outcomes'},indent=2))
