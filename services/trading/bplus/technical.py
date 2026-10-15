"""Causal technical feature snapshot, using completed bars only. No trained edge."""
from statistics import mean,pstdev
from datetime import timedelta
from ..core import _atr,_ema


def features(bars,*,pivot_right=2):
    if len(bars)<35:return {'status':'INSUFFICIENT_HISTORY','bars':len(bars)}
    close=[b.close for b in bars];last=close[-1];atr=_atr(bars,14)
    averages={str(p):mean(close[-p:]) if len(close)>=p else None for p in (20,50,100,200)}
    slope={str(p):(mean(close[-p:])-mean(close[-p-1:-1]))/max(atr,.25) if len(close)>p else None for p in (20,50,100,200)}
    std=pstdev(close[-20:]);mid=mean(close[-20:])
    macd=[_ema(close[:i],12)-_ema(close[:i],26) for i in range(26,len(close)+1)]
    line=macd[-1];signal=_ema(macd,9)
    pivots=[]
    # A pivot at i only exists after pivot_right later completed bars.
    for i in range(2,len(bars)-pivot_right):
        window=bars[i-2:i+pivot_right+1]
        if bars[i].high>max(b.high for b in window if b is not bars[i]):pivots.append(('HIGH',i,bars[i].high))
        if bars[i].low<min(b.low for b in window if b is not bars[i]):pivots.append(('LOW',i,bars[i].low))
    high=next((p for p in reversed(pivots) if p[0]=='HIGH'),None)
    low=next((p for p in reversed(pivots) if p[0]=='LOW'),None)
    fib={}
    if high and low:
        lo,hi=low[2],high[2]
        fib={str(r):hi-r*(hi-lo) for r in (.236,.382,.5,.618,.786)} if hi>lo else {}
    trends={}
    for kind in ('HIGH','LOW'):
        pts=[p for p in pivots if p[0]==kind][-2:]
        if len(pts)==2:
            a,b=pts;m=(b[2]-a[2])/(b[1]-a[1])
            trends[kind]={'level_now':b[2]+m*(len(bars)-1-b[1]),'slope_per_bar':m,
                          'last_pivot_at_utc':bars[b[1]].close_time.isoformat(),
                          'confirmed_at_utc':bars[b[1]+pivot_right].close_time.isoformat()}
    vmean=mean(b.volume for b in bars[-20:])
    return {'status':'COMPLETED_BAR_DESCRIPTIVE','bars':len(bars),'as_of':bars[-1].close_time.isoformat(),
            'close':last,'atr14':atr,'ma':averages,'ma_slope_atr':slope,
            'ma_distance_atr':{p:(last-v)/max(atr,.25) if v else None for p,v in averages.items()},
            'bb':{'middle':mid,'upper':mid+2*std,'lower':mid-2*std},
            'macd':{'line':line,'signal':signal,'histogram':line-signal},'fibonacci':fib,'causal_trendlines':trends,
            'volume_ratio20':bars[-1].volume/vmean if vmean else None,'ma200_available':averages['200'] is not None,
            'evidence_families':['TREND_LEVEL','VOLATILITY_ENVELOPE','MOMENTUM','VOLUME'],
            'score_is_probability':False}


def library_candidates(bars,event_state='UNCERTAIN'):
    """Generate hypotheses; approval/confirmation/risk are separately enforced."""
    f=features(bars)
    if f['status']=='INSUFFICIENT_HISTORY':return []
    if any(b.close_time-a.close_time!=timedelta(minutes=5) for a,b in zip(bars[-21:],bars[-20:])):return []
    prior=bars[-21:-1];last=bars[-1];atr=max(f['atr14'],.25);ma=f['ma']['20']
    direction='LONG' if last.close>ma else 'SHORT'
    result=[]
    def add(family,side,level,kind):
        result.append({'family':family,'side':side,'level':level,'pattern':kind,'atr':atr,
                       'stop_points':1.5*atr,'target_points':3*atr,'research_parameters':True})
    if last.close>max(b.high for b in prior):add('BREAKOUT','LONG',max(b.high for b in prior),'BREAKOUT')
    if last.close<min(b.low for b in prior):add('BREAKOUT','SHORT',min(b.low for b in prior),'BREAKDOWN')
    if f['macd']['histogram']*(1 if direction=='LONG' else -1)>0:add('TREND',direction,ma,'TREND_CONTINUATION')
    if bars[-2].close<ma<last.close:add('PULLBACK','LONG',ma,'RECOVERY')
    if bars[-2].close>ma>last.close:add('PULLBACK','SHORT',ma,'RECOVERY')
    if bars[-2].close<f['bb']['lower']<last.close:add('MEAN_REVERSION','LONG',f['bb']['lower'],'REVERSAL')
    if bars[-2].close>f['bb']['upper']>last.close:add('MEAN_REVERSION','SHORT',f['bb']['upper'],'REVERSAL')
    if event_state=='CONFIRMED_SHIFT':add('EVENT',direction,ma,'EVENT_REACTION')
    return result
