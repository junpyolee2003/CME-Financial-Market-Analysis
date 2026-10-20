"""One-shot independent LS DEMO o3103 RESEARCH chart refresh.

Consumes the existing OVC receiver's shared token (never issues OAuth).
Never mutates operational observations, OVC clocks, model predictions, or orders.
"""
import argparse,json,os
from datetime import datetime,timezone
from pathlib import Path
import httpx
from services.trading.ls_mnq_history import fetch_page,HistoryError
from services.trading.bplus.work15.chart_source import stage_chart_page
from services.trading.bplus.work15.shared_demo_token import consume,token_path

ROOT=Path(__file__).resolve().parents[1]

def main():
 parser=argparse.ArgumentParser()
 parser.add_argument('--contract',default='MNQZ26',choices=['MNQZ26'])
 parser.add_argument('--readcnt',default=12,type=int)
 args=parser.parse_args()
 if not 1<=args.readcnt<=60:raise SystemExit('INVALID_READCOUNT')
 try:
  token,_=consume(token_path(ROOT))
  with httpx.Client(timeout=9,follow_redirects=False,trust_env=False) as client:
   page=fetch_page(client,token,args.contract,None,'',args.readcnt)
  result=stage_chart_page(page['rows'],args.contract,datetime.now(timezone.utc))
  print(json.dumps({'event':'INDEPENDENT_O3103_REFRESH',**result,
      'chart_source':'RESEARCH_ONLY','uses_shared_demo_token':True,
      'operational_bar_promoted':False,'execution_permitted':False}),flush=True)
 except (HistoryError,ValueError,KeyError,OSError) as exc:
  reason=str(exc) if isinstance(exc,(HistoryError,ValueError)) else 'LOCAL_IO_FAILED'
  print(json.dumps({'event':'INDEPENDENT_O3103_REFRESH','status':'BLOCKED',
        'reason':reason if reason.isupper() and len(reason)<90 else 'REFRESH_FAILED',
        'execution_permitted':False}),flush=True)
  raise SystemExit(1)

if __name__=='__main__':main()
