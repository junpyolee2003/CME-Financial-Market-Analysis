"""Reuse Axis 1 operational macro/cross-asset/news without upgrading PIT status."""
from pathlib import Path
from datetime import datetime,timezone
import os
from services.runtime.store import RuntimeStateStore,DEFAULT_ROOT
from .validation import content_hash

class ReadOnlyStore(RuntimeStateStore):
    def __init__(self,root=None):
        self.root=Path(root or os.environ.get('DASHBOARD_PROVIDER_STATE_DIR',str(DEFAULT_ROOT))).resolve()
    def write(self,*args,**kwargs):raise PermissionError('READ_ONLY_BPLUS_CONTEXT')


def context_snapshot(now=None,root=None):
    from services.axis1.operational import analyze
    now=now or datetime.now(timezone.utc)
    report=analyze(ReadOnlyStore(root),now)
    return {'macro':{'model_version':report['macro'].get('model_version','reduced_macro_descriptive_v1'),
                     'status':report['macro']['status'],'regime':report['macro'].get('final_regime'),
                     'source_hash':content_hash(report['macro']),'historical_pit_verified':False},
            'tactical':{'model_version':report['model_id'],'status':report['status'],
                        'rates':report['rates_liquidity_credit'],'cross_assets':report['markets'],
                        'source_hash':content_hash(report['markets']),'forecast_probability':None,'historical_pit_verified':False},
            'news':{'status':report['news']['status'],'sources':report['news']['sources'],
                    'event_coverage':report['event_risk']['status'],'events':report['event_risk'].get('events',[]),
                    'live_subscription_verified':False,'forecast_probability':None,'historical_pit_verified':False},
            'analysis_evaluated_at_utc':now.isoformat(),'source_availability_is_not_analysis_time':True,
            'trade_eligible':False,'execution_permitted':False}
