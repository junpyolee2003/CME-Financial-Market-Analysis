"""Retrospective selector/risk evidence and separate next-open OHLC experiment.

Neither path submits orders. OHLC experiment is not G5/BPlus coordinator parity.
"""
import math
from datetime import timedelta
from .inference import infer_retrospective
from . import SCOPE
from ...policy import select_candidate,size_contracts
from ...risk import AccountRisk
from ...signals import observe,ConfirmationPolicy
from ...weekly import governor
from ...validation import content_hash
from ....core import Bar
from ..contract import timestamp


def risk_params(equity,atr,*,state='NORMAL',risk_fraction=.001):
    return {'equity':equity,'initial_equity':100000.,'session_start_equity':equity,'session_pnl':0.,'stop_points':atr*1.5,'target_points':atr*3,
            'commission_side':1.,'slippage_ticks_side':1.,'margin_per_contract':2000.,'free_margin':max(0,equity),'open_risk':0.,'pending_risk':0.,
            'portfolio_risk_fraction':.01,'risk_fraction':risk_fraction,'gap_stress_multiplier':1.5,'soft_buffer_usd':50.,'max_contracts':20,
            'account_state':state,'orders_known':True,'reconciled':True,'mode':'FAKE_PAPER','expanded_validation_passed':False}

def shadow_candidate(bundle,features,account):
    p=infer_retrospective(bundle,features);e=account.get('equity',100000.);risk=AccountRisk(100000.);risk.mark(e)
    side='LONG' if p['raw_return_prediction']>0 else 'SHORT';atr=features['values'].get('5m.atr14')
    sizing=size_contracts(risk_params(e,atr,state=risk.state)) if atr else {'quantity':0,'blockers':['MISSING_ATR'],'execution_permitted':False}
    candidate={'strategy_id':'RETROSPECTIVE_'+bundle['model_hash'][:12],'version':bundle['version'],'family':'TREND','side':side,
               'release_status':'RESEARCH','operating_status':'NORMAL','approval_scope':SCOPE,'release_evidence_hash':None,'gates':{},
               'approved_regimes':['TREND'],'signal_valid':False,'metric_unit':'R_NET_OF_COSTS','horizon_minutes':bundle['horizon_minutes'],
               'net_lcb_r':None,'cvar_loss_r':None,'mdd_fraction':None,'uncertainty_r':None,'correlation_penalty_r':None,'churn_penalty_r':None,
               'prediction':p,'model_hash':bundle['model_hash'],'feature_vector_hash':features['feature_vector_hash']}
    selection=select_candidate([candidate],'TREND')
    result={'scope':SCOPE,'version':'retrospective.shadow.v1','prediction':p,'selection':selection,'hypothetical_risk_sizing':sizing,
            'risk_state':risk.state,'account_hash':content_hash(account),'side':'FLAT','quantity':0,'execution_permitted':False,
            'reason':'UNAPPROVED_RETROSPECTIVE_CANDIDATE_REJECTED_BY_EXISTING_BPLUS_SELECTOR',
            'weekly':governor([],timestamp(features['decision_time_utc'])),'no_broker_or_account_calls':True}
    return {**result,'shadow_hash':content_hash(result)}

def ohlc_replay(bundle,rows,bars,holdout_start,config,*,predictor=None):
    """Predeclared two-bar confirmation, next-open, stop-first, bounded risk.

    Costs/margin are research assumptions; real monthly MNQ bars only. No absent
    news/C+ data is fabricated: this separate candidate test cannot pass G5.
    """
    predictor=predictor or infer_retrospective
    lookup={r['decision_time_utc']:r for r in rows};actual=bars.sort_values('decision_time_utc').to_dict('records')
    risk=AccountRisk(100000.);cash=100000.;peak=cash;mdd=0.;position=None;pending=None;state=None;trades=[];last_exit=None;consumed=set();daily={}
    policy=ConfirmationPolicy('RETROSPECTIVE_PREDECLARED_TWO_BARS',2,1,.1,15)
    def finish(price,at,reason):
        nonlocal cash,position,last_exit,state
        sign=position['sign'];qty=position['quantity'];exit_price=price-sign*config.slippage_ticks_side*.25
        pnl=(exit_price-position['entry'])*2*qty-2*config.commission_side_usd*qty
        cash+=pnl;risk.closed(reason);risk.mark(cash)
        trades.append({'entry_at':position['entry_at'],'exit_at':at,'side':'LONG' if sign==1 else 'SHORT','quantity':qty,'entry':position['entry'],
                       'stop':position['stop'],'target':position['target'],'exit':exit_price,'net_pnl_usd':pnl,'reason':reason,'model_hash':bundle['model_hash']})
        last_exit=timestamp(at);position=None;state=None
    previous=None
    for b in actual:
        at=b['decision_time_utc'];now=timestamp(at)
        if now<timestamp(holdout_start):previous=b;continue
        gap=previous is None or b['segment_id']!=previous['segment_id'] or timestamp(at)-timestamp(previous['decision_time_utc'])!=timedelta(minutes=5)
        day=b['session_date'];daily.setdefault(day,cash)
        if position:
            sign=position['sign'];stop=position['stop'];target=position['target']
            if (sign==1 and b['open']<=stop) or (sign==-1 and b['open']>=stop):finish(b['open'],at,'GAP_STOP')
            elif (sign==1 and b['open']>=target) or (sign==-1 and b['open']<=target):finish(target,at,'GAP_TARGET_CONSERVATIVE')
            elif (sign==1 and b['low']<=stop) or (sign==-1 and b['high']>=stop):finish(stop,at,'HARD_STOP_STOP_FIRST')
            elif (sign==1 and b['high']>=target) or (sign==-1 and b['low']<=target):finish(target,at,'HARD_TAKE_PROFIT')
            elif gap or now>=position['expires']:finish(b['open'] if gap else b['close'],at,'GAP_OR_PREDECLARED_TIME_EXIT')
        if pending and not position:
            if not gap and now==pending['decision_at']+timedelta(minutes=5) and risk.state in ('NORMAL','REDUCED'):
                sign=pending['sign'];entry=b['open']+sign*config.slippage_ticks_side*.25
                stop_distance=math.ceil(pending['atr']*1.5/.25)*.25;target_distance=math.floor(pending['atr']*3/.25)*.25
                params=risk_params(cash,pending['atr'],state=risk.state);params.update(session_start_equity=daily[day],session_pnl=cash-daily[day],stop_points=stop_distance,target_points=target_distance)
                sized=size_contracts(params)
                if sized['quantity']:
                    position={'sign':sign,'quantity':sized['quantity'],'entry':entry,'entry_at':at,'stop':entry-sign*stop_distance,'target':entry+sign*target_distance,
                              'expires':now+timedelta(minutes=bundle['horizon_minutes'])}
                    # Entry bar may already hit both protections; stop is first.
                    if (sign==1 and b['low']<=position['stop']) or (sign==-1 and b['high']>=position['stop']):finish(position['stop'],at,'ENTRY_BAR_HARD_STOP')
                    elif (sign==1 and b['high']>=position['target']) or (sign==-1 and b['low']<=position['target']):finish(position['target'],at,'ENTRY_BAR_HARD_TARGET')
            pending=None
        mark=cash+((b['close']-position['entry'])*2*position['quantity']*position['sign'] if position else 0)
        risk.mark(mark);peak=max(peak,mark);mdd=max(mdd,1-mark/peak)
        if position and risk.state in ('SOFT_PAUSE','HARD_LOCKOUT'):finish(b['close'],at,'E0_'+risk.state)
        row=lookup.get(at)
        if row and previous is not None and not position and not pending and risk.state in ('NORMAL','REDUCED'):
            # This research re-arm uses a later independent setup. Full B+ C+
            # all-layer reanalysis is deliberately NOT claimed without news/NQ.
            if last_exit and now<=last_exit:previous=b;continue
            p=predictor(bundle,row['features']);atr=row['features']['values'].get('5m.atr14')
            if not atr or p['out_of_distribution']:previous=b;continue
            sign=1 if p['raw_return_prediction']>0 else -1;side='LONG' if sign==1 else 'SHORT'
            cost=(2*config.commission_side_usd+2*config.slippage_ticks_side*.25*2)/(2*b['close'])
            if abs(p['raw_return_prediction'])<=cost:previous=b;continue
            if state and state.get('side') not in (None,side):state=None
            level=state['level'] if state and state.get('status')=='CONFIRMING' else (previous['high'] if sign==1 else previous['low'])
            setup=state['setup_id'] if state and state.get('status')=='CONFIRMING' else 'research-'+content_hash({'at':at,'side':side,'level':level})[:16]
            state=observe(state if state and state.get('status')=='CONFIRMING' else None,Bar(now,b['open'],b['high'],b['low'],b['close'],b['volume']),level,side,atr,policy,setup,available_at_utc=at,decision_time_utc=now)
            if state['status']=='CONFIRMED' and state['signal_id'] not in consumed:
                consumed.add(state['signal_id']);pending={'sign':sign,'atr':atr,'decision_at':now};state=None
        previous=b
    if position:finish(actual[-1]['close'],actual[-1]['decision_time_utc'],'END_OF_ARCHIVE_RESEARCH_EXIT')
    return {'scope':'RETROSPECTIVE_NEXT_OPEN_OHLC_CANDIDATE_NOT_G5_BPLUS_PARITY','trades':trades,'trade_count':len(trades),
            'net_pnl_usd':cash-100000.,'ending_equity_usd':cash,'mdd_fraction':mdd,'risk_state':risk.state,
            'stop_first':True,'next_open_entries':True,'confirmed_5m_bars':2,'dynamic_integer_mnq_sizing':True,
            'full_cplus_and_multilayer_data_verified':False,'official_weekly_count':None,'margin_fee_entitlement_verified':False,
            'validated_strategy':False,'execution_permitted':False,'external_mutations':0}
