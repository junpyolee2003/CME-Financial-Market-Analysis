"""Read-only phase-1 MNQ chart/OVC temporal and price agreement report.

Offsets are hypotheses, not proof of provider clock or contract roll. Uses
only already accepted OVC journal bars; never modifies provider observations.
"""
import argparse,json,sqlite3,collections
from pathlib import Path
import pandas as pd
from decimal import Decimal

F=('open','high','low','close','volume')
def rows(db,sql):
 with sqlite3.connect('file:'+str(Path(db).resolve())+'?mode=ro',uri=True) as c:
  return [json.loads(v) for (v,) in c.execute(sql)]
def comparable(a,b):
 try:return all(Decimal(str(a[k]))==Decimal(str(b[k])) for k in F)
 except (KeyError,ValueError):return False
def report(journal,chart,contract):
 base={'status':'RESEARCH_CROSS_SOURCE_AUDIT','execution_permitted':False,'operational_data_modified':False,
       'clock_attested':False,'contract_roll_verified':False,'candidate_offset_not_certification':True}
 operational=[v for v in rows(journal,"SELECT payload FROM entries WHERE key LIKE 'obs:bar:%'")
              if v.get('kind')=='bar' and v.get('contract')==contract]
 staged=[v for v in rows(chart,"SELECT payload FROM chart_minute ORDER BY id")
         if v.get('contract')==contract and v.get('source')=='LS_DEMO_O3103_CHART_RESEARCH']
 accepted={}
 for v in operational:
  if v.get('provider_clock_verified') is not True or v.get('roll_verified') is not True:
   continue
  at=pd.Timestamp(v['start_at'])
  if at.tzinfo is not None:accepted[at.tz_convert('UTC')]=v
 counts=[]
 for minutes in (-2,-1,0,1,2):
  matched=0;equal=0;differ=0;examples=[]
  for v in staged:
   t=pd.Timestamp(v['start_at'])
   if t.tzinfo is None:continue
   other=accepted.get(t.tz_convert('UTC')+pd.Timedelta(minutes=minutes))
   if other is None:continue
   matched+=1
   if comparable(v,other):equal+=1
   else:
    differ+=1
    if len(examples)<3:examples.append({'o3103_start_utc':t.isoformat(),
     'ovc_start_utc':other['start_at'],'different_fields':[k for k in F
       if str(v.get(k))!=str(other.get(k))]})
  counts.append({'o3103_to_ovc_offset_minutes':minutes,'overlap':matched,
    'equal_ohlcv':equal,'different_ohlcv':differ,'examples':examples})
 return {**base,'journal_accepted_verified_ovc_bars':len(accepted),
  'o3103_research_bars':len(staged),'offset_comparisons':counts,
  'interpretation':('NO_VERIFIED_COMMON_OVC_BARS' if not accepted
                    else 'OBSERVED_MATCHES_ONLY_NOT_CLOCK_ATTESTATION')}
if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--journal',default='/var/lib/work15/work15_shadow.sqlite')
 p.add_argument('--chart',default='data/runtime/competition2026/work15_o3103_chart_source.sqlite')
 p.add_argument('--contract',default='MNQZ26')
 a=p.parse_args()
 try:out=report(a.journal,a.chart,a.contract)
 except (OSError,sqlite3.Error,ValueError,KeyError) as e:out={'status':'BLOCKED',
  'reason':'AUDIT_INPUT_ERROR','error_class':type(e).__name__,'execution_permitted':False}
 print(json.dumps(out,indent=2))
