"""Pure, portable reviewed-strategy selection and FAKE-only shadow risk guard."""
import math

def select_strategy(registry,regime,event_gate,data_ready):
    if not data_ready or event_gate!='PASS':
        return {'strategy_id':None,'side':'FLAT','reason':'DATA_OR_EVENT_GATE_BLOCKED'}
    candidates=[r for r in registry if r.get('approved_release') is True
                and r.get('backtest_status')=='PASSED_OOS' and r.get('source_role','').startswith('ACTUAL_CME_CONTRACT')
                and regime in r.get('validated_regimes',[]) and r.get('expected_net_edge_usd',0)>0]
    if not candidates:
        return {'strategy_id':None,'side':'FLAT','reason':'NO_VALIDATED_APPROVED_STRATEGY'}
    best=max(candidates,key=lambda r:(r['expected_net_edge_usd'],r['strategy_id']))
    return {'strategy_id':best['strategy_id'],'revision':best['revision'],'reason':'VALIDATED_REGIME_MATCH'}

def shadow_guard(candidate,params):
    selection=select_strategy(params.get('registry',[]),params.get('regime'),params.get('event_gate'),params.get('data_ready') is True)
    reasons=[]
    if not selection.get('strategy_id'):reasons.append(selection['reason'])
    if params.get('mode')!='FAKE_PAPER':reasons.append('DEVELOPMENT_FAKE_BROKER_ONLY')
    for key in ('fake_broker_verified','single_owner','positions_reconciled','orders_reconciled','protection_verified'):
        if params.get(key) is not True:reasons.append(key.upper()+'_REQUIRED')
    if params.get('halted') is not False:reasons.append('HARD_STOP_ACTIVE')
    if params.get('open_positions')!=0 or params.get('working_orders')!=0:reasons.append('POSITION_OR_ORDER_ALREADY_EXISTS')
    if candidate.get('side') not in ('LONG','SHORT') or candidate.get('quantity')!=1:reasons.append('NO_VALID_ONE_CONTRACT_SIGNAL')
    money=[params.get(k) for k in ('equity_usd','session_start_equity_usd','realized_pnl_usd','unrealized_pnl_usd')]
    distances=[candidate.get(k) for k in ('stop_distance_points','target_distance_points')]
    if any(not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) for v in money+distances):
        reasons.append('NUMERICAL_RISK_INPUT_REQUIRED')
    else:
        equity,start,realized,unrealized=money
        stop,target=distances
        if equity<=0 or start<=0 or stop<=0 or target<=0:reasons.append('INVALID_RISK_INPUT')
        else:
            # Immutable one-contract .25% trade / 1% day, $1 side, one tick side.
            risk=math.ceil(stop/0.25)*0.25*2+3
            remaining=start*0.01+realized+unrealized
            if risk>min(equity*0.0025,remaining):reasons.append('RISK_BUDGET_INSUFFICIENT')
    allowed=not reasons
    return {'side':candidate.get('side') if allowed else 'FLAT','quantity':1 if allowed else 0,
            'stop_distance_points':candidate.get('stop_distance_points') if allowed else None,
            'target_distance_points':candidate.get('target_distance_points') if allowed else None,
            'risk_allowed_for_fake_only':allowed,'strategy_selection':selection,'blockers':reasons,
            'execution_permitted':False}
