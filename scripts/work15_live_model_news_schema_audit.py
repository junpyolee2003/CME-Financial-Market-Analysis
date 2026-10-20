"""Read-only frozen-model live news feature compatibility audit.

Does not execute inference or touch running services. Reports feature schema
only, never credentials, news text or model prediction.
"""
import argparse,json
from pathlib import Path
from services.trading.bplus.work15.inference import FrozenModels
from services.trading.bplus.work15.news_live_features import make_news_features

def audit(assets):
    models=FrozenModels(assets)
    golden=set(models.golden.columns)
    generated=set(make_news_features([], '2026-10-20T10:00:00Z'))
    groups={}
    for cid,c in models.cases.items():
        key=(c.get('work'),c.get('group'))
        if key not in groups:groups[key]={'cases':0,'examples':[]}
        groups[key]['cases']+=1
        if len(groups[key]['examples'])<2:groups[key]['examples'].append(cid)
    bundles=[]
    for path in sorted(models.files):
        if not path.endswith('_outer.joblib'):continue
        obj=models.load(path)
        cols=getattr(obj,'columns',None)
        if cols is None:continue
        news_cols=[col for col in cols if col.startswith('news_') or col.startswith('coverage_') or col in ('archive_any','archive_both')]
        bundles.append({'path':path,'feature_columns':len(cols),
                        'news_columns_required':news_cols,
                        'news_columns_missing_from_generated':sorted(set(news_cols)-generated),
                        'columns_missing_from_golden':sorted(set(cols)-golden)})
    failed=[x for x in bundles if x['news_columns_missing_from_generated']]
    return {'status':'RESEARCH_SCHEMA_AUDIT','cases':len(models.cases),
      'groups':[{'work':k[0],'group':k[1],**v} for k,v in sorted(groups.items())],
      'bundle_count':len(bundles),
      'bundles_missing_news_features':len(failed),
      'examples_missing':failed[:10],
      'generated_news_columns':sorted(generated),
      'note':'Schema matching is necessary but not proof of real-time feature parity or valid live inference',
      'execution_permitted':False,'service_restarted':False}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--assets',required=True)
    a=p.parse_args();print(json.dumps(audit(Path(a.assets).expanduser()),indent=2))
