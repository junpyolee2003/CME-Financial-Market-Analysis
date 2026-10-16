"""Read-only published research evidence. Never initializes a broker or model."""
from pathlib import Path
import json

def status():
    p=Path(__file__).resolve().parents[5]/'docs/competition2026/realdata_research_summary.json'
    data={'version':'retrospective.status.v1','scope':'EXPLORATORY_RETROSPECTIVE','status':'NOT_RUN','stage1_engineering':'PASS',
          'exploratory_use':'PERMITTED','pit_certified':False,'actual_models_trained':0,'approved_strategies':0,
          'execution_permitted':False,'telegram_live':False,'source_rows':None,'partition_rows':{},'comparisons':[],
          'blockers':['CONDITIONAL_LS_CLOCK_CALENDAR_ROLL','NO_MEASURED_HISTORICAL_RECEIPT','NO_NEWSITEM_ARCHIVE','NO_STRATEGY_RELEASE']}
    if p.is_file():
        try:
            r=json.loads(p.read_text())
            data.update(status=r['status'],actual_models_trained=r['comparisons'],source_rows=r['quality']['raw_rows'],
                        partition_rows=r['partition_rows'],comparisons=r['model_comparison'],report_hash=r['report_hash'],
                        news_ablations=r['ablation_status'],coverage=r['coverage']['observed_features'],shadow_side=r['shadow_side'],shadow_quantity=r['shadow_quantity'])
        except (ValueError,KeyError,OSError):data['status']='REPORT_INVALID'
    return data
