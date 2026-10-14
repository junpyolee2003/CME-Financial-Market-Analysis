"""Credential-free ProgramGarden CodeNode baseline reference (research only)."""
import math

def ema(values, period):
    result=sum(values[:period])/period
    alpha=2.0/(period+1)
    for value in values[period:]:
        result=alpha*value+(1-alpha)*result
    return result

def execute(data, params, context):
    bars=data or []
    def flat(reason, atr=None):
        return {'side':'FLAT','quantity':0,'reason':reason,'atr_points':atr,
                'stop_distance_points':None,'target_distance_points':None,'execution_permitted':False}
    if not bars:
        return flat('NO_BARS')
    for b in bars:
        prices=[b.get(k) for k in ('open','high','low','close')]
        if any(not isinstance(p,(int,float)) or isinstance(p,bool) or not math.isfinite(p) or p<=0 for p in prices):
            return flat('INVALID_BAR_PRICE')
        if b['low']>min(b['open'],b['close']) or b['high']<max(b['open'],b['close']) or b['low']>b['high']:
            return flat('INCONSISTENT_OHLC')
        if not isinstance(b.get('t'),int) or isinstance(b['t'],bool) or b['t']<=0:
            return flat('FIVE_MINUTE_CLOSE_TIME_REQUIRED')
    if any(a['t']>=b['t'] for a,b in zip(bars,bars[1:])):
        return flat('UNSORTED_OR_DUPLICATED_BARS')
    recent=bars[-21:]
    if any(b['t']-a['t']!=300 for a,b in zip(recent,recent[1:])):
        return flat('INCOMPLETE_RECENT_FIVE_MINUTE_HISTORY')
    if len(bars)<180:
        return flat('INSUFFICIENT_HISTORY')
    buckets={}
    for b in bars:
        if b['t']%300:
            return flat('FIVE_MINUTE_CLOSE_TIME_REQUIRED')
        end=((b['t']+899)//900)*900
        buckets.setdefault(end,[]).append(b)
    ht=[]
    for end in sorted(buckets):
        group=buckets[end]
        if [b['t'] for b in group]==[end-600,end-300,end]:
            ht.append(group[-1]['close'])
    if len(ht)<60:
        return flat('INSUFFICIENT_COMPLETED_HTF_BARS')
    fast,slow=ema(ht,20),ema(ht,60)
    tr=[]
    for i in range(len(bars)-14,len(bars)):
        b=bars[i]
        tr.append(max(b['high']-b['low'],abs(b['high']-bars[i-1]['close']),abs(b['low']-bars[i-1]['close'])))
    atr=sum(tr)/14
    if atr<=0:
        return flat('ZERO_ATR')
    prior,last=bars[-21:-1],bars[-1]
    side=('LONG' if fast>slow and last['close']>max(b['high'] for b in prior)
          else 'SHORT' if fast<slow and last['close']<min(b['low'] for b in prior) else 'FLAT')
    if side=='FLAT':
        return flat('NO_CONFIRMED_BREAKOUT',atr)
    stop,target=1.5*atr,3*atr
    # A direction is a research candidate. This node never enables execution.
    return {'side':side,'quantity':1,'reason':'CONFIRMED_5M_BREAKOUT_15M_TREND','atr_points':atr,
            'stop_distance_points':stop,'target_distance_points':target,'execution_permitted':False}
