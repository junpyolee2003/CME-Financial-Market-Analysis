"""Research candidate valuations to existing selector; never bypasses Fake risk."""
from .portable import core_predict,core_digest
from ...policy import select_candidate,FAMILIES


def shadow(bundle,features,account,setups=()):
    prediction=core_predict(bundle,features);price=account.get('mnq_price');candidates=[]
    if type(price) not in (int,float) or price<=0:raise ValueError('ACTUAL_MNQ_PRICE_REQUIRED')
    if account.get('contract')!='MNQZ26':raise ValueError('EXACT_RESEARCH_MNQ_CONTRACT_REQUIRED')
    for setup in setups:
        if setup.get('family') not in FAMILIES[:-1] or setup.get('side') not in ('LONG','SHORT'):raise ValueError('TYPED_STRATEGY_SETUP_REQUIRED')
        stop=setup.get('stop_points')
        if type(stop) not in (int,float) or stop<=0:raise ValueError('FIXED_STOP_REQUIRED')
        direction=1 if setup['side']=='LONG' else -1
        cost=2*bundle['config']['commission_side_usd']+bundle['config']['slippage_ticks_side']
        net=direction*prediction['raw_return_prediction']*price*2-cost
        q=(prediction['return_interval90'][1]-prediction['return_interval90'][0])/2
        adverse=prediction['adverse_fraction'][setup['side']]*price*2
        candidate={**setup,'strategy_id':setup['family']+':'+str(setup.get('setup_id')),'version':bundle['version'],
            'release_status':'RESEARCH','operating_status':'NORMAL','approval_scope':bundle['scope'],'release_evidence_hash':None,'gates':{},
            'model_hash':bundle['model_hash'],'feature_vector_hash':features['feature_vector_hash'],'metric_unit':'R_NET_OF_COSTS',
            'horizon_minutes':bundle['horizon_minutes'],'expected_net_usd':net,'expected_net_r':net/(stop*2),
            'net_lcb_r':(net-q*price*2)/(stop*2),'cvar_loss_r':None,'adverse_estimate_usd':adverse,
            'uncertainty_r':q*price/stop,'mdd_fraction':None,'correlation_penalty_r':None,'churn_penalty_r':None,
            'calibrated_probability':prediction['calibrated_probability'],'probability_is_validated':False,
            'approved_regimes':[],'signal_valid':False}
        if setup['family']=='EVENT' and not setup.get('news_available'):candidate['event_blocker']='NEWS_UNAVAILABLE_NO_TRADE'
        candidates.append(candidate)
    selection=select_candidate(candidates,account.get('regime','UNKNOWN'))
    result=dict(version='core_ml.shadow.v1',scope='RESEARCH_ONLY',prediction=prediction,candidates=candidates,selection=selection,
        side='FLAT',quantity=0,execution_permitted=False,account_hash=core_digest(account),
        blockers=['MODEL_RESEARCH_ONLY','STAGE1_NOT_APPROVED','NO_INDEPENDENT_FINAL_TEST','CONFIRMATION_AND_CPLUS_REQUIRED'])
    return {**result,'shadow_hash':core_digest(result)}

def cycle(engine,now,frames,layers,bridge,*,bundle,feature_snapshot,setups=(),**kwargs):
    # Protective exits/reconciliation execute before any model parse/failure.
    result=engine.cycle(now,frames,layers,bridge,**kwargs)
    snap=engine.broker.snapshot()
    try:
        if feature_snapshot['decision_time_utc']!=result['decision_at_utc']:raise ValueError('MODEL_DECISION_TIME_MISMATCH')
        evidence=shadow(bundle,feature_snapshot,{'mnq_price':bridge.mnq_price,'contract':bridge.mnq_contract,'regime':kwargs.get('regime'),
            'broker_snapshot':snap},setups)
    except (ValueError,KeyError,TypeError,OverflowError) as e:
        evidence=dict(status='BLOCKED',reason=str(e),quantity=0,execution_permitted=False)
    return {**result,'core_ml_shadow':evidence}
