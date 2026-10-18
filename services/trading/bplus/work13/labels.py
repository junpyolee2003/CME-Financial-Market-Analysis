"""Executable next-open barrier payoffs, shared with Work12 execution conventions."""
import numpy as np,pandas as pd
from numba import njit
from ..work12.data import sec

@njit(cache=True)
def outcomes(t,o,hi,lo,c,gap,roll,entries,stops,targets,horizon):
    n=len(entries);pay=np.full((n,2),np.nan);ends=np.zeros(n,np.int64);direction=np.full(n,np.nan)
    for k in range(n):
        i=entries[k]
        if i<0 or i>=len(t) or roll[i] or stops[k]<=0:continue
        final=t[i]+(horizon-1)*60;entry=o[i]
        for sn,side in enumerate((1,-1)):
            stop=entry-side*stops[k];target=entry+side*targets[k]
            for j in range(i,len(t)):
                px=c[j];penalty=0.;done=False
                if j>i and gap[j]:
                    px=o[j];penalty=max(0.,side*(px-entry)+stops[k]);done=True
                elif roll[j]:px=o[j];done=True
                else:
                    stopped=lo[j]<=stop if side==1 else hi[j]>=stop
                    targeted=hi[j]>=target if side==1 else lo[j]<=target
                    if stopped:px=min(stop,o[j]) if side==1 else max(stop,o[j]);done=True
                    elif targeted:px=target;done=True
                    elif t[j]>=final:done=True
                if done:
                    pay[k,sn]=(side*(px-entry)-penalty-2.)/stops[k]
                    ends[k]=max(ends[k],t[j]+60);break
                if j==len(t)-1:ends[k]=0
        # Direction objective uses the same execution horizon, not a future label
        # requiring exact observations which could silently erase adverse gaps.
        j=np.searchsorted(t,final)
        if j<len(t) and t[j]==final:direction[k]=1. if c[j]>entry else 0.
    return pay,ends,direction

def make(minute,frame,horizon):
    t=sec(minute.index);avail=sec(frame.index)+1
    ei=np.searchsorted(t,avail,side='left');safe=np.minimum(ei,len(t)-1)
    ok=(ei<len(t))&(t[safe]-avail<=60)&np.isfinite(frame.atr)&(frame.atr>0)
    ei=np.where(ok,ei,-1)
    stops=np.ceil(frame.atr.to_numpy()*1.5*4)/4;targets=np.floor(frame.atr.to_numpy()*3*4)/4
    p,e,y=outcomes(t,*[minute[c].to_numpy(float) for c in ['open','high','low','close']],minute.unexpected_gap.to_numpy(bool),minute.roll_window.to_numpy(bool),ei,stops,targets,horizon)
    # All heads share a conservative fixed horizon label end, even barriers hit
    # early, plus actual censored exit if later. No inner/test boundary overlap.
    e=np.maximum(e,sec(frame.index)+(horizon+1)*60)
    return pd.DataFrame({'long_R':p[:,0],'short_R':p[:,1],'end_sec':e,'direction':y,'stop':stops,'target':targets},index=frame.index)
