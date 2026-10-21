"""Publish four-family research snapshot atomically; no broker or operational writes."""
import argparse,json,os,tempfile
from pathlib import Path
from scripts.work15_o3103_four_family_research import run
from scripts.work15_four_family_pg_research_handoff import handoff
DEFAULT=Path('/var/lib/work15/four_family_research_latest.json')
def publish(assets,output,timeout=180):
 result=run(assets,timeout)
 payload=handoff(result)
 doc={'event':'WORK15_FOUR_FAMILY_RESEARCH_PUBLICATION',
  'schema':'work15.research.four-family.v1',
  'comparison':result['four_family_experimental_comparison'],
  'research_consensus_direction':result.get('four_family_research_consensus','HOLD'),
  'handoff':payload,'decision_at_utc':payload.get('analysis_timestamp_utc'),
  'analysis_complete':payload['analysis_complete'],
  'execution_permitted':False,'order_intent_created':False}
 path=Path(output);path.parent.mkdir(parents=True,exist_ok=True)
 fd,tmp=tempfile.mkstemp(prefix='.work15_four_family_',suffix='.json',dir=path.parent)
 try:
  with os.fdopen(fd,'w',encoding='utf-8') as f:
   os.fchmod(f.fileno(),0o644)
   json.dump(doc,f,ensure_ascii=False,allow_nan=False)
   f.write('\n');f.flush();os.fsync(f.fileno())
  os.replace(tmp,path)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
 return {'status':'RESEARCH_SNAPSHOT_PUBLISHED','path':str(path),
  'analysis_complete':doc['analysis_complete'],
  'decision_at_utc':doc['decision_at_utc'],'execution_permitted':False,
  'orders_submitted':False}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--assets',required=True)
 p.add_argument('--output',default=str(DEFAULT))
 p.add_argument('--timeout',type=int,default=180)
 a=p.parse_args();print(json.dumps(publish(a.assets,a.output,a.timeout)))
