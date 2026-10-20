"""Research-only aggressive sensitivity analysis on immutable Work13/14 signals.

Independent account for each model/profile/cost. Never imports or changes the
production policy, AccountRisk, ProgramGarden, or any broker transport.
"""
import argparse,json,math
from pathlib import Path
from collections import defaultdict
import pandas as pd
import numpy as np

E0=100000.
PROFILES={
 'aggressive':dict(margin_use=.50,risk_fraction=.03,atr_factor=2.0/1.5),
 'high_risk':dict(margin_use=.75,risk_fraction=.05,atr_factor=2.5/1.5),
 'extreme':dict(margin_use=.90,risk_fraction=.08,atr_factor=3.0/1.5),
}
# Base frozen signals use ~1.5*ATR stops. Wider stops are sensitivity
# perturbations, NOT refitted model features or independently optimized exits.
SOFT=85000.
HARD=70000.
POINT_DOLLARS=2.
CONTRACT_CAP=100

def run_case(minute,signals,profile,cost_scale,margin):
    spec=PROFILES[profile]
    times=minute.index
    source=signals.copy()
    source['eligible']=pd.to_datetime(source.at_utc,utc=True)+pd.Timedelta(seconds=1)
    indices=times.searchsorted(source.eligible,side='left')
    scheduled=defaultdict(list)
    for idx,row in zip(indices,source.to_dict('records')):
        if idx>=len(minute):continue
        # Work12 index denotes first minute available; refuse stale arrivals.
        if times[idx]-row['eligible']>pd.Timedelta(minutes=1):continue
        scheduled[int(idx)].append(row)
    if any(len(v)!=1 for v in scheduled.values()):
        raise ValueError('CONFLICTING_MODEL_SIGNALS')
    cash=E0;equity=E0;peak=E0;drawdown=0.;pos=None
    paused=False;locked=False;blocked=defaultdict(int);ledger=[]
    max_qty=0;max_margin_fraction=0.;session=None;session_start=E0
    last_exit=-1;fee=1.*cost_scale;slip=.25*cost_scale
    for i,(ts,bar) in enumerate(minute.iterrows()):
        op,hi,lo,cl=(float(getattr(bar,n)) for n in ('open','high','low','close'))
        if bar.session!=session:
            session=bar.session
            session_start=cash if pos is None else cash+(op-pos['entry'])*pos['side']*POINT_DOLLARS*pos['qty']
        # Forced liquidation from a prior bar closing beyond hard limit,
        # observed next open, never synthetic prior-close execution.
        if pos is not None and pos.get('force'):
            px=op-pos['side']*slip
            gross=(px-pos['entry'])*pos['side']*POINT_DOLLARS*pos['qty']
            cash+=gross-fee*pos['qty']
            ledger.append(dict(entry_at=pos['at'],exit_at=str(ts),side=pos['side'],quantity=pos['qty'],
                               net_usd=gross-pos['entry_fee']-fee*pos['qty'],reason='HARD_NEXT_OPEN'))
            pos=None;last_exit=i;locked=True
        if i in scheduled and pos is None and i>last_exit:
            s=scheduled[i][0]
            if paused or locked:blocked['ACCOUNT_PAUSED']+=1
            elif bool(bar.roll_window) or bool(bar.unexpected_gap):blocked['GAP_OR_ROLL']+=1
            else:
                stop_dist=math.ceil(float(s['stop_points'])*spec['atr_factor']*4-1e-9)/4
                target_dist=math.floor(float(s['target_points'])*4+1e-9)/4
                if not math.isfinite(stop_dist+target_dist) or min(stop_dist,target_dist)<=0:
                    blocked['INVALID_STOP_TARGET']+=1
                else:
                    # Stress 1.5x and debit entry+exit slippage/commission.
                    risk_per_contract=stop_dist*POINT_DOLLARS*1.5+2*slip*POINT_DOLLARS+2*fee
                    equity_budget=max(0.,cash*spec['risk_fraction'])
                    soft_headroom=max(0.,cash-SOFT)
                    hard_headroom=max(0.,cash-HARD)
                    max_risk=max(0.,min(equity_budget,soft_headroom,hard_headroom))
                    free_margin=max(0.,cash*spec['margin_use'])
                    qty=max(0,min(CONTRACT_CAP,math.floor(max_risk/risk_per_contract),
                                  math.floor(free_margin/margin)))
                    if qty==0:blocked['NO_SAFE_CONTRACT']+=1
                    else:
                        side=int(s['side']);entry=op+side*slip
                        pos=dict(side=side,qty=qty,entry=entry,
                                 stop=entry-side*stop_dist,target=entry+side*target_dist,
                                 at=str(ts),deadline=ts+pd.Timedelta(minutes=int(s['horizon_minutes'])),
                                 entry_fee=qty*fee)
                        cash-=qty*fee
                        max_qty=max(max_qty,qty)
                        max_margin_fraction=max(max_margin_fraction,qty*margin/E0)
        if pos is not None:
            p=pos;side=p['side'];qty=p['qty']
            hard_level=p['entry']+side*(HARD+qty*fee-cash)/(POINT_DOLLARS*qty)
            hard_cross=(lo<=hard_level if side>0 else hi>=hard_level)
            stop_cross=(lo<=p['stop'] if side>0 else hi>=p['stop'])
            target_cross=(hi>=p['target'] if side>0 else lo<=p['target'])
            if bool(bar.unexpected_gap) and i>0:
                fill=op;reason='CENSORED_GAP_OPEN'
            elif bool(bar.roll_window):
                fill=op;reason='ROLL_EXIT'
            elif hard_cross:
                fill=min(op,hard_level) if side>0 else max(op,hard_level)
                reason='HARD_LIMIT'
            elif stop_cross:
                fill=min(op,p['stop']) if side>0 else max(op,p['stop'])
                reason='ATR_STOP'
            elif target_cross:
                fill=p['target'];reason='TARGET'
            elif ts>=p['deadline']:
                fill=cl;reason='TIME'
            else:
                fill=None;reason=None
            if fill is not None:
                exit_px=fill-side*slip
                gross=(exit_px-p['entry'])*side*POINT_DOLLARS*qty
                net=gross-p['entry_fee']-fee*qty
                cash+=gross-fee*qty
                ledger.append(dict(entry_at=p['at'],exit_at=str(ts),side=side,
                                   quantity=qty,net_usd=net,reason=reason))
                pos=None;last_exit=i
        mark=cash if pos is None else cash+(cl-pos['entry'])*pos['side']*POINT_DOLLARS*pos['qty']
        if mark<=HARD:
            locked=True;paused=True
            if pos is not None:pos['force']=True
        elif mark<=SOFT:
            paused=True
        peak=max(peak,mark)
        drawdown=max(drawdown,(peak-mark)/peak)
    if pos is not None:
        p=pos;qty=p['qty'];side=p['side'];px=float(minute.close.iloc[-1])-side*slip
        gross=(px-p['entry'])*side*POINT_DOLLARS*qty
        cash+=gross-fee*qty
        ledger.append(dict(entry_at=p['at'],exit_at=str(minute.index[-1]),side=side,
                           quantity=qty,net_usd=gross-p['entry_fee']-fee*qty,reason='END_WINDOW'))
    return dict(net_usd=round(cash-E0,2),return_pct=round((cash/E0-1)*100,5),
       ending_equity_usd=round(cash,2),max_drawdown_pct=round(drawdown*100,5),
       max_quantity=max_qty,max_margin_fraction_of_initial=round(max_margin_fraction,5),
       soft_triggered=paused,hard_triggered=locked,blocked=dict(blocked),trades=ledger)

def weekly_frequency(trades,start):
    """Four nonoverlapping 7-day competition weeks, entry counted once."""
    counts=[0,0,0,0]
    for t in trades:
        at=pd.Timestamp(t['entry_at'])
        week=int((at-start).total_seconds()//(7*86400))
        if not 0<=week<4:raise ValueError('TRADE_ENTRY_OUTSIDE_28DAY_WINDOW')
        counts[week]+=1
    return dict(weekly_trades=counts,weekly_min_trades=min(counts),
        weekly_2plus_pass=all(n>=2 for n in counts),
        weeks_below_goal=sum(n<2 for n in counts))

def main(src,out,margin):
    if not (margin>0 and math.isfinite(margin)):raise ValueError('INVALID_MARGIN')
    src=Path(src).expanduser().resolve();dest=Path(out).expanduser().resolve()
    if dest==src or src in dest.parents:raise ValueError('REQUIRE_SEPARATE_OUTPUT')
    if (dest/'summary.json').exists():raise FileExistsError('IMMUTABLE_OUTPUT_EXISTS')
    meta=json.loads((src/'signal_matrix_report.json').read_text())
    if meta.get('status')!='WORK13_WORK14_28DAY_SIGNALS_EXPORTED' or meta.get('failed_cases')!=0:
        raise ValueError('INCOMPLETE_UPSTREAM_REPLAY')
    start=pd.Timestamp(meta['window_start']);end=pd.Timestamp(meta['window_end'])
    if end-start!=pd.Timedelta(days=28):raise ValueError('NOT_28_DAYS')
    minute=pd.read_pickle(src/'features/cache/minute.pkl')
    minute=minute[(minute.index>=start)&(minute.index<end)].copy()
    signals=pd.read_csv(src/'model_signal_matrix.csv')
    if minute.empty or signals.empty:raise ValueError('EMPTY_SOURCE')
    if not pd.to_datetime(signals.at_utc,utc=True).between(start,end,inclusive='left').all():
        raise ValueError('SIGNALS_OUTSIDE_WINDOW')
    dest.mkdir(parents=True,exist_ok=True)
    results=[];trades=[]
    for case,subset in signals.groupby('case_id',sort=True):
        for profile in PROFILES:
            for scale in (1,2,4):
                result=run_case(minute,subset,profile,scale,margin)
                ledger=result.pop('trades')
                frequency=weekly_frequency(ledger,start)
                for tr in ledger:
                    trades.append(dict(case_id=case,profile=profile,cost_multiplier=scale,**tr))
                results.append(dict(case_id=case,profile=profile,cost_multiplier=scale,
                                    trades=len(ledger),**frequency,**result))
        print('PROFILE_COMPARISON_DONE',case,flush=True)
    pd.DataFrame(results).drop(columns=['blocked']).to_csv(dest/'comparison.csv',index=False)
    pd.DataFrame(trades).to_csv(dest/'trades.csv',index=False)
    summary={'status':'RESEARCH_AGGRESSIVE_28_DAY_RESULTS','initial_equity_usd':E0,
      'start':str(start),'end':str(end),'soft_equity_usd':SOFT,'hard_equity_usd':HARD,
      'profiles':PROFILES,'margin_per_contract_usd':margin,
      'margin_source':'USER_SUPPLIED_LS_SECURITIES_MNQ_DEC_2026_PRODUCT_SCREENSHOT_2026_10_20',
      'margin_history_verified':False,
      'scenario_count':len(results),'active_model_count':int(signals.case_id.nunique()),
      'weekly_minimum_trades_required':2,'weekly_frequency_definition':'4 successive 7-day windows from start; count executed entries only',
      'cost_4x_weekly_eligible_count':sum(r['weekly_2plus_pass'] for r in results if r['cost_multiplier']==4),
      'cost_4x_sorted':[r for r in results if r['cost_multiplier']==4],
      'execution_permitted':False,'approved':False,
      'limitations':['28D SINGLE EXPOSED WINDOW; NOT AN INDEPENDENT HOLDOUT',
        'FREQUENCY IS HARD EVALUATION GATE, NOT AN ORDER GENERATION QUOTA',
        'NO AGGREGATED CROSS-MODEL PORTFOLIO',
        'WIDER STOP DISTANCES ARE COUNTERFACTUAL; FROZEN ORIGINAL SIGNALS ARE NOT RETRAINED',
        'HISTORICAL NQ CONTINUOUS PRICES NOT VERIFIED MNQ CONTRACT FILLS',
        '2026-10-20 LS SECURITIES SCREEN MARGIN APPLIED COUNTERFACTUALLY TO 2025 DATA; NO VERIFIED HISTORICAL MARGIN OR BROKER FREE MARGIN',
        'NO INTRAMINUTE ORDERING / STOP-TARGET TIE USES STOP FIRST',
        'LOSS LIMITS CAN BE EXCEEDED BY SLIPPAGE OR GAPS']}
    (dest/'summary.json').write_text(json.dumps(summary,indent=2))
    return {'status':summary['status'],'scenarios':len(results),'trades':len(trades),
      'summary_path':str(dest/'summary.json'),'comparison_path':str(dest/'comparison.csv')}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--signals',required=True);p.add_argument('--out',required=True)
    p.add_argument('--margin',type=float,default=4637.)
    a=p.parse_args();print(json.dumps(main(a.signals,a.out,a.margin),indent=2))
