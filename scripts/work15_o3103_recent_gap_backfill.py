"""Bounded LS DEMO o3103 recent-gap backfill using receiver's existing shared token.

No OAuth issuance, order endpoints, operational bar promotion, or clock attestation.
Historical observations stay immutable in the existing research staging archive.
"""
import argparse,json
from pathlib import Path
import httpx
from services.trading.ls_mnq_history import StagingArchive,collect,DEFAULT_ARCHIVE,HistoryError
from services.trading.bplus.work15.shared_demo_token import consume,token_path

ROOT=Path(__file__).resolve().parents[1]

def main():
 p=argparse.ArgumentParser()
 p.add_argument('--pages',type=int,default=6)
 p.add_argument('--archive',default=str(DEFAULT_ARCHIVE))
 a=p.parse_args()
 if not 1<=a.pages<=8:raise SystemExit('INVALID_PAGE_LIMIT')
 try:
  token,_=consume(token_path(ROOT))
  archive=StagingArchive(Path(a.archive))
  with httpx.Client(timeout=15,follow_redirects=False,trust_env=False) as client:
   output=collect(client,token,'MNQZ26',archive,max_pages=a.pages,readcnt=180,
                  pace_seconds=1.2,resume_backfill=False,
                  research_settlement_seconds=180)
  print(json.dumps({'event':'WORK15_O3103_BOUNDED_BACKFILL',**output,
       'existing_shared_token_only':True,'clock_attested':False,
       'operational_bars_promoted':0,'execution_permitted':False},indent=2))
 except (HistoryError,ValueError,OSError) as exc:
  reason=str(exc)
  print(json.dumps({'event':'WORK15_O3103_BOUNDED_BACKFILL','status':'BLOCKED',
    'reason':reason if reason.isupper() and len(reason)<95 else 'BACKFILL_FAILED',
    'staging_preserved':True,'execution_permitted':False},indent=2))
  raise SystemExit(1)

if __name__=='__main__':main()
