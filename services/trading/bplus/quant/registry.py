"""Research artifact store != validated release registry. No transport activation."""
import json,sqlite3,math
from pathlib import Path
from .portable import infer
from .contract import timestamp
from ..validation import content_hash,gates
from ..policy import select_candidate

class ModelRegistry:
    def __init__(self,path):
        self.path=str(path)
        with sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS numeric_releases(model_hash TEXT PRIMARY KEY, payload TEXT NOT NULL)')
    def register_validated(self,bundle,report,evidence,*,reviewer_attestation):
        # A fitted research bundle may not enter the validated registry, including synthetic QA.
        if content_hash({k:v for k,v in bundle.items() if k!='model_hash'})!=bundle.get('model_hash'):raise ValueError('MODEL_HASH_MISMATCH')
        original={k:v for k,v in report.items() if k!='report_hash'}
        if content_hash(original)!=report.get('report_hash'):raise ValueError('REPORT_HASH_MISMATCH')
        if bundle['scope']!='REAL_PIT_REVIEWED' or report['scope']!='REAL_PIT_REVIEWED':raise ValueError('REAL_PIT_VALIDATION_REQUIRED')
        if not bundle.get('calibrator') or report.get('multiple_testing_adjusted') is not True:raise ValueError('CALIBRATION_AND_MULTIPLE_TESTING_REQUIRED')
        if not all(evidence.get(k) is True for k in ('calibration_reviewed','uncertainty_coverage_reviewed','feature_incremental_value_reviewed')):raise ValueError('CALIBRATION_UNCERTAINTY_ABLATION_REVIEW_REQUIRED')
        if report['data_hash']!=bundle['data_hash'] or evidence.get('data_hash')!=bundle['data_hash'] or evidence.get('model_hash')!=bundle['model_hash'] or evidence.get('report_hash')!=report['report_hash']:raise ValueError('MODEL_EVIDENCE_BINDING_REQUIRED')
        if gates(evidence)['status']!='REVIEW_ELIGIBLE_NOT_APPROVED' or not isinstance(reviewer_attestation,str) or len(reviewer_attestation)!=64:raise ValueError('REVIEWED_G0_G5_REQUIRED')
        comparisons=[r for r in report['comparisons'] if r.get('model_hash')==bundle['model_hash']]
        if not comparisons or any(r['holdout']['metrics'].get('expected_net_double_cost',-1) is None or r['holdout']['metrics']['expected_net_double_cost']<=0 for r in comparisons):raise ValueError('BOUND_POSITIVE_STRESSED_HOLDOUT_REQUIRED')
        release={'model_hash':bundle['model_hash'],'version':bundle['version'],'status':'VALIDATED_SHADOW',
                 'report_hash':report['report_hash'],'reviewer_attestation':reviewer_attestation,'evidence_hash':content_hash(evidence),
                 'gates':gates(evidence)['gates'],'execution_permitted':False}
        with sqlite3.connect(self.path) as db:db.execute('INSERT INTO numeric_releases VALUES(?,?)',(bundle['model_hash'],json.dumps(release,sort_keys=True)))
        return release
    def list_validated(self):
        with sqlite3.connect(self.path) as db:return [json.loads(p) for p, in db.execute('SELECT payload FROM numeric_releases ORDER BY model_hash')]

def shadow_decision(bundle,features,account,*,validation_metrics=None,stop_points=10.,commission_side=1.,slippage_ticks_side=1.):
    """Quantitative evidence reaches existing selector as RESEARCH, never bypassing approval."""
    if stop_points<=0 or not math.isfinite(stop_points):raise ValueError('STOP_DISTANCE_REQUIRED')
    prediction=infer(bundle,features);m=validation_metrics or {};price=account.get('mnq_price')
    valid_price=type(price) in (int,float) and math.isfinite(price) and price>0
    side='LONG' if prediction['raw_return_prediction']>0 else 'SHORT'
    cost=2*commission_side+2*slippage_ticks_side*.25*2
    expected=(abs(prediction['raw_return_prediction'])*price*2-cost)/(stop_points*2) if valid_price else None
    candidate={'strategy_id':'NUMERIC_'+bundle['model_hash'][:16],'version':bundle['version'],'family':'TREND','side':side,
               'release_status':'RESEARCH','operating_status':'NORMAL','approval_scope':bundle['scope'],'release_evidence_hash':None,
               'gates':{},'approved_regimes':['TREND'],'signal_valid':False,'metric_unit':'R_NET_OF_COSTS','horizon_minutes':bundle['horizon_minutes'],
               'net_lcb_r':m.get('net_lcb_r'),'cvar_loss_r':m.get('cvar_loss_r'),'mdd_fraction':m.get('mdd_fraction'),
               'uncertainty_r':(prediction['return_interval90'][1]-prediction['return_interval90'][0])*price/(2*stop_points) if valid_price else None,
               'correlation_penalty_r':m.get('correlation_penalty_r'),'churn_penalty_r':m.get('churn_penalty_r'),
               'expected_net_r':expected,'calibrated_probability':prediction['calibrated_probability'],
               'calibration_version':prediction['calibration_version'],'data_hash':prediction['data_hash'],
               'model_hash':bundle['model_hash'],'feature_vector_hash':features['feature_vector_hash']}
    selection=select_candidate([candidate],'TREND')
    result={'version':'numeric.shadow.v1','prediction':prediction,'candidate':candidate,'selection':selection,
            'account_hash':content_hash(account),'side':'FLAT','quantity':0,'scope':'SHADOW','execution_permitted':False,
            'blockers':['STAGE1_BLOCKED','NUMERIC_MODEL_NOT_RELEASE_APPROVED','FIVE_MINUTE_CONFIRMATION_AND_CPLUS_REQUIRED']}
    return {**result,'shadow_hash':content_hash(result)}

def run_shadow_cycle(engine,now,frames,layers,bridge,*,bundle,feature_snapshot,**kwargs):
    # Existing hard exits/ledger/risk/counter/confirmation always run before new inference.
    result=engine.cycle(now,frames,layers,bridge,**kwargs)
    account=engine.broker.snapshot()
    try:
        if timestamp(feature_snapshot['decision_time_utc'])!=timestamp(result['decision_at_utc']):raise ValueError('NUMERIC_ASOF_MISMATCH')
        shadow=shadow_decision(bundle,feature_snapshot,{'equity_usd':account['equity_usd'],'risk':account['account_risk'],
                                                      'position':account['position'],'mnq_price':bridge.mnq_price if bridge else None})
    except (ValueError,KeyError,TypeError,OverflowError) as exc:
        shadow={'scope':'SHADOW','status':'INVALID_NUMERIC_EVIDENCE','reason':str(exc),'execution_permitted':False,'side':'FLAT','quantity':0}
    result={**result,'numeric_shadow':shadow};result['decision_id']='bplus-'+content_hash(result)[:32]
    with engine.broker.db() as db:
        engine.broker.check_fence(db,now)
        engine.broker.set(db,'bplus_last_decision',result)
        engine.broker.event(db,'NUMERIC_SHADOW_EVIDENCE',{'decision_id':result['decision_id'],'shadow':shadow},now)
    return result

def status():
    path=Path(__file__).resolve().parents[4]/'docs/competition2026/bplus_numeric_qa_summary.json'
    result={'version':'numeric.shadow.v1','scope':'RESEARCH_ONLY','stage1':'BLOCKED','execution_permitted':False,
            'validated_models':0,'calibrated_real_probability':None,'real_model_adoptions':0,
            'status':'NOT_RUN','blockers':['NO_VERIFIED_NQ_INTRADAY_CHAIN','NO_HISTORICAL_RECEIPT_NEWS_CONSENSUS','STAGE1_BLOCKED']}
    if path.is_file():
        try:
            report=json.loads(path.read_text())
            result.update(status='SYNTHETIC_QA_ONLY',qa_report_hash=report['report_hash'],qa_rows=report['rows'],
                          qa_comparisons=report['comparisons'],feature_dictionary_count=report['feature_dictionary_count'],
                          actual_data_audit=report.get('actual_data_audit'),shadow_hash=report.get('shadow_hash'))
        except (KeyError,ValueError,OSError):result['status']='REPORT_INVALID'
    return result
