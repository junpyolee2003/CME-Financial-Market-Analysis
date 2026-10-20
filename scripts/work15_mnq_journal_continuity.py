"""Read-only latest MNQ journal continuity audit. No network or service mutation."""
import json,sqlite3,collections,argparse
from datetime import datetime,timezone,timedelta
def utc(s):return datetime.fromisoformat(s.replace('Z','+00:00')).astimezone(timezone.utc)
def main():
 p=argparse.ArgumentParser();p.add_argument('--db',default='/var/lib/work15/work15_shadow.sqlite');p.add_argument('--limit',type=int,default=1000);a=p.parse_args()
 db=sqlite3.connect('file:'+a.db+'?mode=ro',uri=True,timeout=6)
 try:
  data=[json.loads(x[0]) for x in db.execute("SELECT payload FROM entries WHERE key LIKE 'obs:bar:%' ORDER BY seq DESC LIMIT ?",(a.limit,))]
 finally:db.close()
 data.sort(key=lambda x:utc(x['start_at']))
 gaps=collections.Counter();segments=[];current=[]
 for row in data:
  if current:
   diff=int((utc(row['start_at'])-utc(current[-1]['start_at'])).total_seconds()//60)
   if diff!=1:
    gaps[str(diff)]+=1
    segments.append(current);current=[]
  current.append(row)
 if current:segments.append(current)
 now=datetime.now(timezone.utc)
 newest=data[-1] if data else None
 result={'status':'READ_ONLY_MNQ_JOURNAL_CONTINUITY','bars_examined':len(data),
 'contract':newest.get('contract') if newest else None,
 'latest_start_at':newest.get('start_at') if newest else None,
 'latest_received_at':newest.get('received_at') if newest else None,
 'latest_receipt_age_seconds':round((now-utc(newest['received_at'])).total_seconds()) if newest else None,
 'discontinuity_minutes':gaps,
 'last_segments':[{'start':x[0]['start_at'],'end':x[-1]['start_at'],'bars':len(x)} for x in segments[-8:]],
 'longest_contiguous_minutes':max((len(x) for x in segments),default=0),
 'required_daily_context_available':False,
 'trading_authorized':False}
 print(json.dumps(result,indent=2,default=dict))
if __name__=='__main__':main()
