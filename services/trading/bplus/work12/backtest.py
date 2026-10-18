"""One-minute ordered, next-available-open, one-contract research simulator.

No future coverage filter. Unknown gaps cause explicit conservative censor penalty,
never a fabricated historical stop execution. Continuous NQ != actual MNQ fills.
"""
import numpy as np
import pandas as pd
from numba import njit
from scipy.stats import norm
from .data import sec,ET

REASONS={1:'STOP',2:'TARGET',3:'TIME',4:'CENSORED_DATA_GAP',5:'ROLL_WINDOW',6:'SESSION_LOSS',7:'HARD_LOSS',8:'END_FOLD'}

@njit(cache=True,nogil=True)
def core(t,o,h,l,c,session,gap,roll,exit_hour,side,stops,targets,minutes,days,cost=2.,risk_limit=1000.):
    n=len(t);trades=np.zeros((max(1,np.count_nonzero(side)),15));daily=np.zeros(n);nr=0
    cash=100000.;equity=cash;peak=equity;mdd=0.;adverse_mdd=0.;lastsession=-1;session_start=equity
    pos=0;entry=0.;entry_i=0;stop=0.;target=0.;endtime=0;endsession=0;last_exit=-1;exposed=0;ambiguous=0;blocked=0;halt=False
    for i in range(n):
        if session[i]!=lastsession:
            session_start=cash+(pos*(o[i]-entry)*2 if pos else 0);lastsession=session[i]
        if not pos and side[i] and i>last_exit and not roll[i] and not halt:
            risk=stops[i]*2+cost*2
            if stops[i]>0 and targets[i]>0 and risk<=risk_limit and cash>=2000 and cash-session_start>-1000:
                pos=side[i];entry=o[i];entry_i=i;stop=entry-pos*stops[i];target=entry+pos*targets[i]
                endtime=t[i]+minutes[i]*60;endsession=session[i]+max(days[i]-1,0);cash-=cost
            else:blocked+=1
        if pos:
            exposed+=1;reason=0;px=c[i];penalty=0.
            # Current open is observed; any unknown prior path remains censored.
            if i>entry_i and gap[i]:
                px=o[i];observed=pos*(px-entry);penalty=max(0.,observed+abs(entry-stop));reason=4
            elif roll[i]:px=o[i];reason=5
            else:
                stopped=l[i]<=stop if pos==1 else h[i]>=stop
                targeted=h[i]>=target if pos==1 else l[i]<=target
                if stopped and targeted:ambiguous+=1
                # Session/account loss levels are genuine protective price thresholds.
                loss_distance=(cash-session_start+1000)/2
                loss_price=entry-pos*loss_distance
                hard_distance=(cash-90000)/2;hard_price=entry-pos*hard_distance
                daily_stop=l[i]<=loss_price if pos==1 else h[i]>=loss_price
                hard_stop=l[i]<=hard_price if pos==1 else h[i]>=hard_price
                if stopped:
                    px=min(stop,o[i])if pos==1 else max(stop,o[i]);reason=1
                if daily_stop and (not reason or (loss_price>px if pos==1 else loss_price<px)):
                    px=min(loss_price,o[i])if pos==1 else max(loss_price,o[i]);reason=6
                if hard_stop and (not reason or (hard_price>px if pos==1 else hard_price<px)):
                    px=min(hard_price,o[i])if pos==1 else max(hard_price,o[i]);reason=7
                if not reason and targeted:px=target;reason=2
                if not reason and ((days[entry_i]==0 and t[i]>=endtime-60)or(days[entry_i]>0 and session[i]>=endsession and exit_hour[i])):
                    px=c[i];reason=3
            if i==n-1 and not reason:px=c[i];reason=8
            adverse=cash+pos*((l[i]if pos==1 else h[i])-entry)*2
            # Report a conservative within-minute adverse mark separately from close MTM.
            adverse_mdd=max(adverse_mdd,peak-adverse)
            if reason:
                gross=pos*(px-entry);cash+=(gross-penalty)*2-cost
                trades[nr,:]=np.array([entry_i,i,pos,entry,px,stop,target,gross,penalty,cost,(gross-penalty-cost)*2,reason,t[i]-t[entry_i]+60,session[entry_i],0.])
                nr+=1;pos=0;last_exit=i
        equity=cash+(pos*(c[i]-entry)*2 if pos else 0)
        peak=max(peak,equity);mdd=max(mdd,peak-equity)
        if equity<=90000:halt=True
        daily[i]=equity
    return trades[:nr],daily,mdd,adverse_mdd,exposed,ambiguous,blocked

def simulate(minute,signals,*,cost=2.,risk_limit=1000.):
    """signals index=decision close, available_at explicit; no repeated position entry."""
    n=len(minute);a=np.zeros((5,n));side,stop,target,mins,days=a
    times=sec(minute.index)
    if len(signals):
        available=sec(signals.available_at);entry=np.searchsorted(times,available,side='left')
        ok=(entry<n);safe=np.minimum(entry,n-1);ok&=(times[safe]-available<=60)&(times[safe]>=available)
        # Latest decision wins only between DIFFERENT timestamps. Duplicate/conflicting decisions forbidden.
        if signals.index.duplicated().any():raise ValueError('DUPLICATE_SIGNAL_BAR')
        ids=entry[ok];r=signals.iloc[np.flatnonzero(ok)]
        if len(np.unique(ids))!=len(ids):raise ValueError('CONFLICTING_PENDING_ENTRY')
        side[ids]=r.side.to_numpy();stop[ids]=np.ceil(r.stop.to_numpy()/.25)*.25;target[ids]=np.floor(r.target.to_numpy()/.25)*.25
        mins[ids]=r.minutes.to_numpy();days[ids]=r.days.to_numpy()
    et=minute.index.tz_convert(ET);eh=((et.hour==16)&(et.minute>=55)).astype(bool)
    raw,equity,mdd,adverse,exposed,ambig,blocked=core(times,*[minute[k].to_numpy(dtype=float)for k in ('open','high','low','close')],
      minute.session.to_numpy(dtype=np.int64),minute.unexpected_gap.to_numpy(dtype=bool),minute.roll_window.to_numpy(dtype=bool),np.asarray(eh),
      side.astype(np.int64),stop,target,mins.astype(np.int64),days.astype(np.int64),float(cost),float(risk_limit))
    tr=pd.DataFrame(raw,columns=['entry_i','exit_i','side','entry','exit','stop','target','gross_points','censor_penalty_points','cost_points','net_usd','reason_id','holding_seconds','session','reserved'])
    if len(tr):
        tr['entry_time']=minute.index[tr.entry_i.astype(int)];tr['exit_time']=minute.index[tr.exit_i.astype(int)]+pd.Timedelta(minutes=1)
        tr['reason']=tr.reason_id.map(REASONS);tr['net_points']=tr.net_usd/2
        tr['execution_quality']=np.where(tr.reason_id==4,'CENSORED_RESEARCH_PENALTY','OBSERVED_OHLC_PROXY')
    eq=pd.Series(equity,index=minute.index,name='equity_usd')
    day_key=(n,int(times[0]),int(times[-1]))
    if minute.attrs.get('w12_day_key')!=day_key:
        keys=minute.index.tz_convert(ET).tz_localize(None).normalize().asi8
        minute.attrs['w12_day_last']=tuple(np.flatnonzero(np.r_[keys[1:]!=keys[:-1],True]).tolist())
        minute.attrs['w12_day_key']=day_key
    eq.attrs['day_last']=minute.attrs['w12_day_last']
    return tr,eq,{'max_drawdown_usd':float(mdd),'adverse_intraminute_drawdown_usd':float(adverse),'exposure':float(exposed/max(n,1)),
      'ambiguous_stop_target_minutes':int(ambig),'risk_blocked_entries':int(blocked),'censored_trades':int((tr.reason_id==4).sum()),'cost_points':cost}

def daily_equity(equity):
    if 'day_last'in equity.attrs:
        r=equity.iloc[list(equity.attrs['day_last'])].copy();r.index=r.index.tz_convert(ET).tz_localize(None).normalize();r.attrs={};return r
    return equity.groupby(equity.index.tz_convert(ET).date).last()

def summarize(trades,equity,extra):
    if len(equity)==0:return {'trades':0,'net_usd':0}
    byday=daily_equity(equity)
    ret=byday.pct_change().dropna();p=trades.net_usd.to_numpy()if len(trades)else np.array([])
    profit=p[p>0].sum();loss=-p[p<0].sum();sd=ret.std();down=ret[ret<0].std()
    years=max((equity.index[-1]-equity.index[0]).total_seconds()/86400/365.25,1/365.25)
    total=equity.iloc[-1]/100000-1;cagr=(equity.iloc[-1]/100000)**(1/years)-1 if equity.iloc[-1]>0 else -1
    mdd=extra['max_drawdown_usd']/100000
    out={'trades':len(p),'net_usd':float(p.sum()),'return_pct':float(total*100),'annualized_return_pct':float(cagr*100),
       'max_drawdown_pct_initial':float(mdd*100),'sharpe':float(np.sqrt(252)*ret.mean()/sd)if sd>0 else 0.,
       'sortino':float(np.sqrt(252)*ret.mean()/down)if down>0 else 0.,'calmar':float(cagr/mdd)if mdd>0 else 0.,
       'profit_factor':float(profit/loss)if loss>0 else None,'win_rate':float((p>0).mean())if len(p)else None,
       'payoff':float(p[p>0].mean()/-p[p<0].mean())if np.any(p>0)and np.any(p<0)else None,
       'mean_trade_usd':float(p.mean())if len(p)else None,'mean_hold_hours':float(trades.holding_seconds.mean()/3600)if len(p)else 0.,
       'trades_per_observed_day':float(len(p)/max(len(byday),1)),'cvar95_daily_usd':float(byday.diff().dropna().nsmallest(max(1,int(.05*len(byday)))).mean()),**extra}
    return out

def block_interval(daily_dollars,seed=1218,repeats=600):
    x=np.asarray(daily_dollars,dtype=float);rng=np.random.default_rng(seed)
    if not len(x):return [None,None]
    length=min(5,len(x));nblocks=int(np.ceil(len(x)/length))
    starts=rng.integers(0,len(x),(repeats,nblocks))
    ids=((starts[:,:,None]+np.arange(length)[None,None,:])%len(x)).reshape(repeats,-1)[:,:len(x)]
    return np.quantile(x[ids].sum(axis=1),[.025,.975]).tolist()

def multiple_search_penalty(sharpe,days,trials):
    """Conservative Bonferroni one-sided daily-SR approximation; no fake DSR."""
    z=sharpe/np.sqrt(252)*np.sqrt(max(days,1));raw=norm.sf(z)
    return min(1.,float(raw*max(trials,1)))
