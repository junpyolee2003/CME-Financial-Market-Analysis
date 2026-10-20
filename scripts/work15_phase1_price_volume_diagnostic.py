"""Read-only OVC/o3103 price-only match diagnostic, no provider promotion."""
import argparse,json,sqlite3
from pathlib import Path
from decimal import Decimal
import pandas as pd
def read(path,sql):
 with sqlite3.connect('file:'+str(Path(path).resolve())+'?mode=ro',uri=True) as db:return [json.loads(v) for (v,) in db.execute(sql)]
def run(journal,chart):
 o=read(journal,"SELECT payload FROM entries WHERE key LIKE 'obs:bar:%'")
 c=read(chart,"SELECT payload FROM chart_minute ORDER BY id")
 lookup={pd.Timestamp(v['start_at']).tz_convert('UTC'):v for v in o if v.get('contract')=='MNQZ26' and v.get('provider_clock_verified') is True and v.get('roll_verified') is True}
 result=[]
 for offset in [-2,-1,0,1,2]:
  n=px=ohlc=vol=close=open_=0;field={k:0 for k in ('open','high','low','close','volume')}
  examples=[]
  for v in c:
   if v.get('contract')!='MNQZ26':continue
   a=pd.Timestamp(v['start_at'])
   if a.tzinfo is None:continue
   t=a.tz_convert('UTC')
   q=lookup.get(t+pd.Timedelta(minutes=offset))
   if q is None:continue
   try:
    eq={k:Decimal(str(q[k]))==Decimal(str(v[k])) for k in field}
   except (ValueError,KeyError):continue
   n+=1
   for k,yes in eq.items():field[k]+=int(yes)
   px+=int(all(eq[k] for k in ('open','high','low','close')))
   ohlc+=int(all(eq.values()))
   vol+=int(eq['volume']);close+=int(eq['close']);open_+=int(eq['open'])
   if len(examples)<2 and (not all(eq.values())):
    examples.append({'at_utc':t.isoformat(),'o3103_ohlcv':{k:v[k] for k in field},
      'ovc_ohlcv':{k:q[k] for k in field}})
  result.append({'offset_minutes':offset,'compared':n,'price_ohlc_exact':px,
   'price_close_exact':close,'price_open_exact':open_,'volume_exact':vol,
   'full_ohlcv_exact':ohlc,'matching_fields':field,'examples':examples})
 return {'status':'RESEARCH_PRICE_VOLUME_DIAGNOSTIC','offsets':result,
 'clock_attested':False,'roll_verified':False,'execution_permitted':False,
 'operational_data_modified':False,'interpretation':'Fieldwise matches are evidence only; not provider attestation.'}
if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--journal',default='/var/lib/work15/work15_shadow.sqlite')
 p.add_argument('--chart',default='data/runtime/competition2026/work15_o3103_chart_source.sqlite')
 a=p.parse_args()
 try:result=run(a.journal,a.chart)
 except (OSError,sqlite3.Error,ValueError,KeyError) as e:result={'status':'BLOCKED','reason':'INPUT_ERROR','error_class':type(e).__name__}
 print(json.dumps(result,indent=2))
