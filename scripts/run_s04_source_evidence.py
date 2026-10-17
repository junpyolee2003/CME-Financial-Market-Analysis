"""Reproduce S0/S1 without credentials or network; inputs remain unchanged."""
import argparse,json,hashlib,sys,gzip
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from services.axis2_stage1.market_qa import qa_prices,aggregate
from services.axis2_stage1.pit import join_frame
from services.trading.bplus.evidence.ls_marketdata import probe
from services.trading.bplus.w1.models import validate_study


def run(raw,candidate,price_only,manifest,release,study,out):
    out.mkdir(parents=True,exist_ok=False)
    paths=[raw,candidate,price_only,manifest,release/'axis1_feature_events.csv',release/'feature_registry.json']
    before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    prices,a5,a15,gaps,sessions,quality=qa_prices(raw,candidate,price_only,manifest)
    events=pd.read_csv(release/'axis1_feature_events.csv');registry=json.loads((release/'feature_registry.json').read_text())
    joined,pit=join_frame(prices,events,registry);counts={}
    for m in (1,5,10,15,60):
        a=aggregate(prices,m);(out/f'mnq_{m}m.csv.gz').write_bytes(gzip.compress(a.to_csv(index=False,lineterminator='\n').encode(),mtime=0));counts[str(m)]=len(a)
    (out/'mnq_axis1.csv.gz').write_bytes(gzip.compress(joined.to_csv(index=False,lineterminator='\n').encode(),mtime=0))
    assert before=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    receipt={'version':'s04.source.evidence.v1','input_sha256':before,'quality':quality,'pit':pit,'completed_bars':counts,
      'study':validate_study(study),'marketdata':[probe('','','NQZ26'),probe('','','MNQZ26')],
      'economic_event_rows':len(events),'actual_news_rows':0,'actual_forward_rows':0,
      'macro_scope':'PUBLICATION_HISTORY_PLUS_60S_NOT_MEASURED_HISTORICAL_RECEIPT',
      'daily_weekly':'NO_PROVIDER_SPECIAL_SESSION_ATTESTATION_NO_MA200_CLAIM',
      'G_INT3':'BLOCKED','execution_permitted':False}
    receipt['outputs']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir()}
    (out/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('raw','candidate','price-only','manifest','release','study','out'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=run(a.raw,a.candidate,a.price_only,a.manifest,a.release,a.study,a.out);print(json.dumps(r,indent=2))
