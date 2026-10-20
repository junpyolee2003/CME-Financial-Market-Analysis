"""Historical integrated Work10 policy rehearsal; research only.

Uses real causal Work10 technical candidates and AccountRisk/size_contracts.
NQ continuous prices proxy MNQ; intrabar simultaneous touch chooses STOP.
Not Work13/14 AI model inference, not broker-realistic backtest.
"""
import argparse,json,math
from pathlib import Path
from types import SimpleNamespace
import numpy as np,pandas as pd
from services.trading.bplus.work12.data import load_minute,resample_complete
from services.trading.bplus.technical import library_candidates
from services.trading.bplus.risk import AccountRisk
from services.trading.bplus.policy import size_contracts
from scripts.work15_work12_source_preflight import audit
ROOT=Path(__file__).resolve().parents[1]
E0=100000.
def run(out):
    manifest=audit(ROOT)
    if manifest['status']!='SOURCE_READY':raise ValueError('WORK12_MARKET_SOURCE_NOT_VERIFIED')
    source=next(r['path'] for r in manifest['files'] if r['file']=='market/nq_1min_2022_2025.csv')
    minute,_=load_minute(source)
    bars=resample_complete(minute,5)
    segments=(bars.index.to_series().diff()!=pd.Timedelta(minutes=5)).cumsum().to_numpy()
    risk=AccountRisk(E0)
    equity=E0;peak=E0;max_dd=0.;trades=[];rejections={}
    count={'TREND':0,'BREAKOUT':0,'PULLBACK':0,'MEAN_REVERSION':0}
    # Predeclare only 5-min closed observations; signals cannot trade their own bar.
    records=[SimpleNamespace(close_time=t.to_pydatetime(),open=float(row.open),high=float(row.high),
             low=float(row.low),close=float(row.close),volume=float(row.volume))
             for t,row in bars.iterrows()]
    position=None;session=None;session_open=E0;last_signal=None;stops=0
    for i,bar in enumerate(records):
        seg=segments[i];history=records[max(0,i-205):i+1]
        if len(history)<35 or segments[max(0,i-205)]!=seg:
            start=i
            while start>0 and segments[start-1]==seg:start-=1
            history=records[max(start,i-205):i+1]
        # Only prior completed signal may enter at this bar's OPEN.
        if position is None and last_signal and last_signal['index']==i-1 and segments[i-1]==seg:
            signal=last_signal['candidate'];side=1 if signal['side']=='LONG' else -1
            if risk.mark(equity) not in ('NORMAL','REDUCED'):
                rejections['ACCOUNT_PAUSED']=rejections.get('ACCOUNT_PAUSED',0)+1
            else:
                capital=equity
                margin_per=2000. # RESEARCH hypothesis, NOT a broker-fetched margin
                params=dict(mode='FAKE_PAPER',equity=capital,initial_equity=E0,
                  session_start_equity=session_open,session_pnl=equity-session_open,
                  stop_points=signal['stop_points'],target_points=signal['target_points'],
                  commission_side=1.,slippage_ticks_side=1.,margin_per_contract=margin_per,
                  free_margin=max(0,capital*.7),open_risk=0.,pending_risk=0.,
                  portfolio_risk_fraction=.01,risk_fraction=.001,
                  gap_stress_multiplier=1.5,soft_buffer_usd=50.,
                  max_contracts=100,orders_known=True,reconciled=True,
                  account_state=risk.state,expanded_validation_passed=False)
                sized=size_contracts(params);qty=sized['quantity']
                if qty:
                    entry=bar.open+side*.25;stop=entry-side*signal['stop_points'];target=entry+side*signal['target_points']
                    position=dict(entry=entry,stop=stop,target=target,side=side,qty=qty,
                                  entry_i=i,entry_time=str(bar.close_time),family=signal['family'])
                    count[signal['family']]+=1
                else:
                    for reason in sized['blockers']:rejections[reason]=rejections.get(reason,0)+1
        # Conservative fill if BOTH stop and target touched in same observed bar.
        if position:
            p=position;side=p['side']
            stop_hit=(bar.low<=p['stop'] if side==1 else bar.high>=p['stop'])
            target_hit=(bar.high>=p['target'] if side==1 else bar.low<=p['target'])
            gap=(bar.open<p['stop'] if side==1 else bar.open>p['stop'])
            exit_price=(min(p['stop'],bar.open) if side==1 else max(p['stop'],bar.open)) if stop_hit else p['target'] if target_hit else None
            reason='STOP' if stop_hit else 'TARGET' if target_hit else None
            if exit_price is None and i-p['entry_i']>=3:
                exit_price=bar.close;reason='TIME'
            if exit_price is not None:
                exit_price-=side*.25
                net=(exit_price-p['entry'])*side*2*p['qty']-2*p['qty'] # $1 per side commission
                equity+=net;risk.closed(reason)
                trades.append(dict(entry_time=p['entry_time'],exit_time=str(bar.close_time),
                  family=p['family'],side='LONG' if side==1 else 'SHORT',
                  quantity=p['qty'],entry=p['entry'],exit=exit_price,reason=reason,
                  net_usd=net,equity=equity))
                position=None
        # Mark-to-market equity for account-wide -6/-10 pause/lock.
        mtm=equity if not position else equity+(bar.close-position['entry'])*position['side']*2*position['qty']
        state=risk.mark(mtm)
        peak=max(peak,mtm);max_dd=max(max_dd,(peak-mtm)/peak)
        day=bar.close_time.astimezone(__import__('zoneinfo').ZoneInfo('America/New_York')).date()
        if day!=session:session=day;session_open=equity
        last_signal=None
        if i+1<len(records) and segments[i+1]==seg and not position and state in ('NORMAL','REDUCED') and len(history)>=35:
            choices=library_candidates(history)
            chosen=[c for c in choices if c['family'] in count]
            if chosen and len({c['side'] for c in chosen})==1:
                # Require at least two consecutive completed 5m direction confirmations.
                if i>0 and segments[i-1]==seg:
                    prior=library_candidates(history[:-1])
                    if any(q['side']==chosen[0]['side'] and q['family']==chosen[0]['family'] for q in prior):
                        last_signal={'index':i,'candidate':chosen[0]}
            elif chosen:rejections['DIRECTION_CONFLICT']=rejections.get('DIRECTION_CONFLICT',0)+1
    out=Path(out).expanduser().resolve()
    if ROOT==out or ROOT in out.parents:raise ValueError('OUTPUT_MUST_BE_OUTSIDE_REPOSITORY')
    out.mkdir(parents=True,exist_ok=True)
    if (out/'integrated_report.json').exists():raise FileExistsError('OUTPUT_EXISTS')
    pd.DataFrame(trades).to_csv(out/'trades.csv',index=False)
    report=dict(status='WORK10_INTEGRATED_RESEARCH_REHEARSAL',mode='RESEARCH_ONLY',
      initial_equity_usd=E0,ending_equity_usd=equity,closed_trades=len(trades),
      net_realized_usd=equity-E0,max_mark_to_market_drawdown_fraction=max_dd,
      max_quantity_observed=max((p['quantity'] for p in trades),default=0),
      trade_families=count,rejections=rejections,
      account_soft_pause_threshold=94000.,account_hard_lockout_threshold=90000.,
      contract_sizing='WORK10_POLICY_DYNAMIC_WITH_RESEARCH_2000_MARGIN_ASSUMPTION',
      limitations=['NO_WORK13_WORK14_AI_INFERENCE','SIMPLIFIED_TWO_BAR_DIRECTION_CONFIRMATION',
       'SYNTHETIC_MARGIN_NOT_BROKER_VERIFIED','RESEARCH_SIMULTANEOUS_TOUCH_STOP_FIRST',
       'NQ_CONTINUOUS_ROLL_UNVERIFIED','NO_INDEPENDENT_TEST','ONE_5M_BAR_INTRABAR_PATH_UNKNOWN',
       'NOT_BROKER_EXECUTABLE'],execution_permitted=False,approved=False)
    (out/'integrated_report.json').write_text(json.dumps(report,indent=2))
    return report
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True)
    args=p.parse_args();print(json.dumps(run(args.out),indent=2))
