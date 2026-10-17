"""Pure arithmetic for offline native CodeNode parity, never an order transport.

The original saved model arithmetic and B+ policy are embedded verbatim by the
runner. These functions do not train, approve, read files or contact a service.
"""
import math
from statistics import mean, pstdev
from datetime import datetime, timedelta
from ..quant.core_ml.portable import research_predict
from ..quant.r1.portable import combine
from ..policy import portable_decide


def cfa_completed(bars):
    """Eight causal CFA hypotheses from an explicitly completed 5-minute tail.

    Full warmup is required. Gaps, mixed contracts/segments and future bars are
    rejected. This adapter does not certify the archive's exchange timestamps.
    """
    if len(bars) < 22:
        raise ValueError('W2_CFA_22_COMPLETED_BARS_REQUIRED')
    bars = bars[-22:]
    for b in bars:
        if b.get('complete') is not True:
            raise ValueError('W2_COMPLETED_BARS_REQUIRED')
        if any(type(b.get(k)) not in (int, float) or not math.isfinite(b[k]) for k in ('close','volume')):
            raise ValueError('W2_FINITE_BAR_REQUIRED')
        if b['close'] <= 0 or b['volume'] < 0:
            raise ValueError('W2_POSITIVE_PRICE_REQUIRED')
    if len({(b['segment_id'], b['contract']) for b in bars}) != 1:
        raise ValueError('W2_GAP_OR_ROLL_BOUNDARY')
    for a,b in zip(bars,bars[1:]):
        ta = datetime.fromisoformat(a['decision_time_utc'].replace('Z','+00:00'))
        tb = datetime.fromisoformat(b['decision_time_utc'].replace('Z','+00:00'))
        if ta.tzinfo is None or tb.tzinfo is None or tb-ta != timedelta(minutes=5):
            raise ValueError('W2_GAP_OR_ROLL_BOUNDARY')
    c = [b['close'] for b in bars]
    returns = [b/a-1 for a,b in zip(c,c[1:])]
    rs = returns[-20:]; vol = pstdev(rs); previous_vol = pstdev(returns[-21:-1])
    m15, m60 = c[-1]/c[-4]-1, c[-1]/c[-13]-1
    center=mean(rs); m2=mean([(r-center)**2 for r in rs]); m3=mean([(r-center)**3 for r in rs])
    # Unbiased Fisher-Pearson sample skew, matching pandas Rolling.skew.
    skew=math.sqrt(20*19)/18*m3/m2**1.5 if m2 else 0.
    previous_volume=mean([b['volume'] for b in bars[-21:-1]])
    return {'cfa.tsmom15':m15,'cfa.tsmom60':m60,
        'cfa.risk_momentum15':m15/(vol*math.sqrt(3)) if vol else None,
        'cfa.risk_momentum60':m60/(vol*math.sqrt(12)) if vol else None,
        'cfa.skew20':skew,'cfa.downside_vol20':math.sqrt(mean([min(r,0)**2 for r in rs])),
        'cfa.abnormal_volume20':bars[-1]['volume']/previous_volume if previous_volume else None,
        'cfa.shock_z20':returns[-1]/previous_vol if previous_vol else None}


def technical_completed(bars,prefix,minutes):
    """Original segment-seeded retrospective technical definitions, stdlib.

    Whole completed segment is needed for the EMA seed. A trailing 220-bar
    slice is insufficient for original EMA parity and is not silently used.
    Daily/hourly features with no actual input remain missing outside this API.
    """
    if not bars:return {}
    for a,b in zip(bars,bars[1:]):
        ta=datetime.fromisoformat(a['decision_time_utc'].replace('Z','+00:00'))
        tb=datetime.fromisoformat(b['decision_time_utc'].replace('Z','+00:00'))
        if ta.tzinfo is None or tb.tzinfo is None or tb-ta!=timedelta(minutes=minutes):
            raise ValueError('W2_TECHNICAL_COMPLETED_GRID')
    if len({(b['segment_id'],b['contract']) for b in bars})!=1 or any(b.get('complete') is not True for b in bars):
        raise ValueError('W2_TECHNICAL_SEGMENT_BOUNDARY')
    for b in bars:
        if any(type(b.get(k)) not in (int,float) or not math.isfinite(b[k]) for k in ('open','high','low','close','volume')):
            raise ValueError('W2_FINITE_BAR_REQUIRED')
    c=[b['close'] for b in bars];n=len(c);last=c[-1]
    if min(c)<=0:raise ValueError('W2_POSITIVE_PRICE_REQUIRED')
    tr=[max(b['high']-b['low'],abs(b['high']-c[i-1]),abs(b['low']-c[i-1])) if i else b['high']-b['low'] for i,b in enumerate(bars)]
    atr=max(.25,mean(tr[-14:])) if n>=14 else None
    r=[b/a-1 for a,b in zip(c,c[1:])]
    std=pstdev(c[-20:]) if n>=20 else None;mid=mean(c[-20:]) if n>=20 else None
    vals={'return1':r[-1] if r else None,'realized_vol20':pstdev(r[-20:]) if len(r)>=20 else None,
        'atr14':atr,'volume_ratio20':bars[-1]['volume']/mean([b['volume'] for b in bars[-20:]]) if n>=20 and sum(b['volume'] for b in bars[-20:]) else None,
        'bb_position':(last-(mid-2*std))/(4*std) if std else None,'bb_width':4*std/last if std is not None else None}
    def ema(values,period):
        result=[None]*len(values)
        if len(values)<period:return result
        result[period-1]=mean(values[:period]);alpha=2/(period+1)
        for i in range(period,len(values)):result[i]=alpha*values[i]+(1-alpha)*result[i-1]
        return result
    e12,e26=ema(c,12),ema(c,26)
    line=[a-b for a,b in zip(e12[25:],e26[25:])];sig=ema(line,9)
    vals['macd_atr']=(line[-1]-sig[-1])/atr if sig and sig[-1] is not None and atr else None
    for period in (20,50,100,200):
        ma=mean(c[-period:]) if n>=period else None
        vals['ma'+str(period)+'_distance_atr']=(last-ma)/atr if ma is not None and atr else None
        vals['ma'+str(period)+'_slope_atr']=(ma-mean(c[-period-1:-1]))/atr if n>period and atr else None
    pivots={'HIGH':[],'LOW':[]}
    for i in range(2,n-2):
        if i<n-220:continue
        window=[b for j,b in enumerate(bars[i-2:i+3]) if j!=2]
        if bars[i]['high']>max(b['high'] for b in window):pivots['HIGH'].append((i,bars[i]['high']))
        if bars[i]['low']<min(b['low'] for b in window):pivots['LOW'].append((i,bars[i]['low']))
    for ratio in (.236,.382,.5,.618,.786):
        hi=pivots['HIGH'][-1][1] if pivots['HIGH'] else None;lo=pivots['LOW'][-1][1] if pivots['LOW'] else None
        vals['fib'+str(ratio)+'_distance_atr']=(last-(hi-ratio*(hi-lo)))/atr if hi is not None and lo is not None and hi>lo and atr else None
    for kind,pts in pivots.items():
        value=None
        if len(pts)>=2 and atr:
            (a,x),(b,y)=pts[-2:];value=(last-(y+(y-x)/(b-a)*(n-1-b)))/atr
        vals['trend_'+kind+'_distance_atr']=value
    return {prefix+'.'+name:value for name,value in vals.items()}


def native_payload(data):
    """Original snapshots -> all 12 experts -> three same-target ensembles.

    Candidate evaluation uses the existing independent policy verbatim. All
    market-data candidates remain RESEARCH, so eligibility/quantity stay zero.
    No selector output is an external order or a production release approval.
    """
    fs=data['features']; models=data['models']
    forecasts={key:research_predict(bundle,fs) for key,bundle in models.items()}
    ensembles={str(h):combine([forecasts[str(h)+':'+k] for k in ('ridge','logistic','lightgbm','xgboost')],
                    'SAME_TARGET_EQUAL_MEAN',data['plan_hash']) for h in (5,15,60)}
    p=ensembles['15']; candidates=[]
    for family in ('TREND','BREAKOUT','PULLBACK','MEAN_REVERSION','EVENT'):
        candidates.append({'strategy_id':'W2_'+family,'version':'w2.native.research.v1','family':family,
            'side':'LONG' if p['raw_return_prediction']>0 else 'SHORT',
            'release_status':'RESEARCH','operating_status':'NORMAL',
            'approval_scope':'EXPLORATORY_RETROSPECTIVE','release_evidence_hash':None,'gates':{},
            'approved_regimes':[],'signal_valid':False,'metric_unit':'R_NET_OF_COSTS','horizon_minutes':15,
            'net_lcb_r':None,'cvar_loss_r':None,'mdd_fraction':None,'uncertainty_r':None,
            'correlation_penalty_r':None,'churn_penalty_r':None,
            'model_hash':p['model_hash'],'feature_vector_hash':p['feature_vector_hash']})
    decision=portable_decide({'candidates':candidates,'regime':'UNVALIDATED','fixture':False,
                             'data_blockers':['STAGE1_PIT_BLOCKED','MODEL_RESEARCH_ONLY']})
    return {'forecasts':forecasts,'ensembles':ensembles,'decision':decision,
            'cfa':cfa_completed(data['bars']) if data.get('bars') else None,
            'technical':{**technical_completed(data.get('bars',[]),'5m',5),
                         **technical_completed(data.get('bars15',[]),'15m',15)},
            'execution_permitted':False,'external_orders':0}

