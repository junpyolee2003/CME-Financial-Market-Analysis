"""Portable deterministic FAKE-only policy, shared verbatim with PG CodeNode.

No transport, clock, credentials, filesystem, model training or release mutation.
All numeric tuning beyond E0 -6/-10 is an unapproved RESEARCH parameter.
"""
import math

RISK_FRACTIONS = (0, .0005, .001, .0015, .0025, .0035, .005)
FAMILIES = ('TREND','BREAKOUT','PULLBACK','MEAN_REVERSION','EVENT','NO_TRADE')


def finite(*values):
    return all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in values)


def select_candidate(candidates, regime, *, fixture=False, urgent=False):
    eligible=[];rejected=[]
    for c in candidates:
        reason=[]
        if c.get('family') not in FAMILIES[:-1]:reason.append('UNKNOWN_STRATEGY_FAMILY')
        if c.get('release_status')!='APPROVED' or c.get('operating_status') not in ('NORMAL','REDUCED'):
            reason.append('STRATEGY_NOT_APPROVED_OR_PAUSED')
        scope='SYNTHETIC_QA_ONLY' if fixture else 'REAL_DATA_REVIEWED'
        if c.get('approval_scope')!=scope or not c.get('release_evidence_hash'):reason.append('RELEASE_SCOPE_OR_EVIDENCE')
        if c.get('gates')!={f'G{i}':'PASS' for i in range(6)}:reason.append('G0_G5_NOT_PASSED')
        if regime not in c.get('approved_regimes',[]):reason.append('REGIME_NOT_VALIDATED')
        if c.get('side') not in ('LONG','SHORT') or c.get('signal_valid') is not True:reason.append('NO_VALID_INDEPENDENT_SIGNAL')
        values=[c.get(k) for k in ('net_lcb_r','cvar_loss_r','mdd_fraction','uncertainty_r','correlation_penalty_r','churn_penalty_r')]
        if not finite(*values):reason.append('MISSING_VALIDATION_METRICS')
        elif values[0]<=0 or any(v<0 for v in values[1:]) or values[2]>.10:reason.append('NONPOSITIVE_NET_EDGE_OR_RISK')
        # All expectations/CVaR/penalties in stop-risk units for the SAME horizon.
        if c.get('metric_unit')!='R_NET_OF_COSTS' or c.get('horizon_minutes')!=15:reason.append('INCOMPARABLE_METRIC_UNITS_OR_HORIZON')
        if reason:rejected.append({'strategy_id':c.get('strategy_id'),'reasons':reason});continue
        score=values[0]-.25*values[1]-values[2]-.25*sum(values[3:])
        if score<=0:rejected.append({'strategy_id':c['strategy_id'],'reasons':['NONPOSITIVE_CONSERVATIVE_UTILITY']});continue
        eligible.append({**c,'selection_score_r':score})
    # Opposite model opinions alone never veto a qualified positive-utility candidate.
    eligible.sort(key=lambda c:(-c['selection_score_r'],c['strategy_id'],c['version']))
    return {'selected':eligible[0] if eligible else None,'eligible_count':len(eligible),'rejected':rejected,
            'conflict_present':len({c['side'] for c in eligible})>1,
            'weekly_evaluation_priority':'ELEVATED' if urgent else 'NORMAL',
            'reason':'BEST_APPROVED_NET_UTILITY' if eligible else 'NO_QUALIFIED_STRATEGY',
            'execution_permitted':False}


def size_contracts(p):
    blockers=[]
    names=('equity','initial_equity','session_start_equity','session_pnl','stop_points','target_points',
           'commission_side','slippage_ticks_side','margin_per_contract','free_margin','open_risk','pending_risk',
           'portfolio_risk_fraction','risk_fraction','gap_stress_multiplier','soft_buffer_usd')
    if not finite(*(p.get(k) for k in names)):return {'quantity':0,'blockers':['FINITE_RISK_INPUT_REQUIRED'],'execution_permitted':False}
    e,e0=p['equity'],p['initial_equity'];f=p['risk_fraction']
    if f not in RISK_FRACTIONS:blockers.append('UNREGISTERED_RESEARCH_RISK_FRACTION')
    if p.get('mode')!='FAKE_PAPER':blockers.append('EXTERNAL_TRANSPORT_LOCKED')
    if e<=0 or e0<=0 or p['session_start_equity']<=0 or p['stop_points']<=0 or p['target_points']<=0 or p['margin_per_contract']<=0:
        blockers.append('INVALID_POSITIVE_RISK_INPUT')
    if any(p[k]<0 for k in ('commission_side','slippage_ticks_side','free_margin','open_risk','pending_risk','soft_buffer_usd')):
        blockers.append('NEGATIVE_RISK_INPUT')
    if not 0<p['portfolio_risk_fraction']<=.01 or p['gap_stress_multiplier']<1:blockers.append('INVALID_PORTFOLIO_STRESS_POLICY')
    if type(p.get('max_contracts')) is not int or not 1<=p['max_contracts']<=100:blockers.append('INVALID_RESEARCH_CONTRACT_CAP')
    if p.get('orders_known') is not True or p.get('reconciled') is not True:blockers.append('BROKER_STATE_UNCERTAIN')
    if p.get('account_state') in ('SOFT_PAUSE','HARD_LOCKOUT','PAUSED'):blockers.append('ACCOUNT_RISK_PAUSED')
    if f>.0025 and p.get('expanded_validation_passed') is not True:blockers.append('EXPANDED_RISK_NOT_VALIDATED')
    if blockers:return {'quantity':0,'blockers':blockers,'execution_permitted':False}
    if p.get('account_state')=='REDUCED':f=min(f,.0005)
    distance=math.ceil(p['stop_points']/.25)*.25
    cost=2*p['commission_side']+2*p['slippage_ticks_side']*.25*2
    per_contract=distance*2+cost
    stressed=distance*2*p['gap_stress_multiplier']+cost
    committed=p['open_risk']+p['pending_risk']
    ceilings={'trade':e*f,'daily':p['session_start_equity']*.01+p['session_pnl']-committed,
              'portfolio':e*p['portfolio_risk_fraction']-committed,
              'soft_headroom':e-.94*e0-p['soft_buffer_usd']-committed,
              'hard_headroom':e-.90*e0-committed}
    budget=max(0,min(ceilings.values()))
    q=min(p['max_contracts'],int(budget//stressed),int(p['free_margin']//p['margin_per_contract']))
    return {'quantity':q,'research_contract_cap':p['max_contracts'],'risk_fraction_applied':f,'per_contract_stop_loss_usd':per_contract,
            'per_contract_stressed_loss_usd':stressed,'total_stressed_loss_usd':q*stressed,'ceilings_usd':ceilings,
            'blockers':[] if q else ['NO_SAFE_INTEGER_CONTRACT'],'execution_permitted':False}


def portable_decide(data):
    selected=select_candidate(data.get('candidates',[]),data.get('regime'),fixture=data.get('fixture') is True,urgent=data.get('weekly_urgent') is True)
    blockers=list(data.get('data_blockers',[]))
    size={'quantity':0,'blockers':['NO_QUALIFIED_STRATEGY'],'execution_permitted':False}
    if selected['selected']:
        candidate=selected['selected']
        params={**data.get('risk',{}),'stop_points':candidate.get('stop_points'),'target_points':candidate.get('target_points')}
        params['expanded_validation_passed']=(candidate.get('expanded_validation_passed') is True and candidate.get('expanded_gates')=={f'G{i}':'PASS' for i in range(6)} and len(candidate.get('expanded_evidence_hash',''))==64)
        if candidate['operating_status']=='REDUCED':params['risk_fraction']=min(params.get('risk_fraction',0),.0005)
        size=size_contracts(params);blockers+=size['blockers']
    else:blockers.append('NO_QUALIFIED_STRATEGY')
    allowed=bool(selected['selected']) and not blockers and size['quantity']>0
    return {'schema_version':'2.0.0','selected_strategy':selected['selected']['strategy_id'] if allowed else None,
            'side':selected['selected']['side'] if allowed else 'FLAT','quantity':size['quantity'] if allowed else 0,
            'selection':selected,'sizing':size,'blockers':sorted(set(blockers)),
            'fake_entry_eligible':allowed,'execution_permitted':False,'mode':'FAKE_PAPER'}
