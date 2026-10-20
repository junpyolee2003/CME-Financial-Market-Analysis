"""Research only: frozen Work13/14 signals -> independent $100k, 28-day MNQ-proxy accounts."""
import argparse,json,math
from pathlib import Path
from collections import defaultdict
import pandas as pd
from services.trading.bplus.policy import size_contracts
from services.trading.bplus.risk import AccountRisk
from scripts.work15_price_only_candidate import ROOT
E0=100000.

def replay(m,signals,mult=1,margin=2000.):
    m=m.sort_index();sig=signals.copy()
    sig['eligible']=pd.to_datetime(sig.at_utc,utc=True)+pd.Timedelta(seconds=1)
    idx=m.index.searchsorted(sig.eligible,side='left')
    schedule=defaultdict(list)
    for j,row in zip(idx,sig.to_dict('records')):
        if j<len(m):schedule[int(j)].append(row)
    if any(len(v)>1 for v in schedule.values()):raise ValueError('AMBIGUOUS_SAME_MINUTE_SIGNALS')
    cash=E0;peak=E0;maxdd=0.;risk=AccountRisk(E0);pos=None;trades=[];blocked=defaultdict(int)
    last_exit=-1;current_session=None;session_start=E0;max_qty=0;max_margin=0.
    soft=False;hard=False;side_fee=1.*mult;slip=.25*mult
    for i,(t,b) in enumerate(m.iterrows()):
        o,h,l,c=[float(getattr(b,k)) for k in ('open','high','low','close')]
        if b.session!=current_session:
            current_session=b.session
            session_start=cash if pos is None else cash+pos['side']*(o-pos['entry'])*2*pos['qty']
        if pos is None and i>last_exit and i in schedule:
            s=schedule[i][0]
            if risk.state not in ('NORMAL','REDUCED'):blocked['ACCOUNT_PAUSED']+=1
            elif bool(b.roll_window) or bool(b.unexpected_gap):blocked['UNVERIFIED_ROLL_OR_GAP']+=1
            else:
                st=math.ceil((float(s['stop_points'])-1e-9)*4)/4
                tg=math.floor((float(s['target_points'])+1e-9)*4)/4
                if st<=0 or tg<=0 or not math.isfinite(st+tg):blocked['INVALID_PROTECTION']+=1
                else:
                    par=dict(mode='FAKE_PAPER',equity=cash,initial_equity=E0,
                      session_start_equity=session_start,session_pnl=cash-session_start,
                      stop_points=st,target_points=tg,commission_side=side_fee,
                      slippage_ticks_side=mult,margin_per_contract=margin,
                      free_margin=max(cash*.7,0.),open_risk=0.,pending_risk=0.,
                      portfolio_risk_fraction=.01,risk_fraction=.001,
                      gap_stress_multiplier=1.5,soft_buffer_usd=50.,max_contracts=100,
                      orders_known=True,reconciled=True,account_state=risk.state,
                      expanded_validation_passed=False)
                    size=size_contracts(par);qty=size['quantity']
                    if qty<1:
                        for e in size['blockers']:blocked[e]+=1
                    else:
                        side=int(s['side']);entry=o+side*slip
                        pos=dict(entry=entry,qty=qty,side=side,
                          stop=entry-side*st,target=entry+side*tg,
                          stop_points=st,target_points=tg,entry_at=str(t),
                          deadline=t+pd.Timedelta(minutes=int(s['horizon_minutes'])),
                          fee_paid=qty*side_fee,force=False)
                        cash-=pos['fee_paid']
                        max_qty=max(max_qty,qty);max_margin=max(max_margin,qty*margin/E0)
        if pos is not None:
            p=pos;side=p['side'];q=p['qty']
            stop_hit=l<=p['stop'] if side==1 else h>=p['stop']
            target_hit=h>=p['target'] if side==1 else l<=p['target']
            # Hard 10% limit is checked against conservative within-minute extrema.
            hard_price=p['entry']+side*(.90*E0-cash)/(2*q)
            hard_hit=l<=hard_price if side==1 else h>=hard_price
            if p['force']:
                px=o;reason='HARD_NEXT_OPEN'
            elif hard_hit:
                px=min(hard_price,o) if side==1 else max(hard_price,o);reason='HARD_INTRABAR'
            elif bool(b.unexpected_gap) and i>0:
                # Do not invent an intrabar stop fill across an unobserved gap.
                px=o;reason='DATA_GAP_EXIT'
            elif stop_hit:
                px=min(p['stop'],o) if side==1 else max(p['stop'],o);reason='ATR_STOP'
            elif target_hit:px=p['target'];reason='ATR_TARGET'
            elif bool(b.roll_window):px=o;reason='ROLL_EXIT'
            elif t>=p['deadline']:px=c;reason='TIME_EXIT'
            else:px=None;reason=None
            if px is not None:
                xp=px-side*slip
                gross=(xp-p['entry'])*side*2*q
                net=gross-p['fee_paid']-side_fee*q
                cash+=gross-side_fee*q
                risk.closed('STOP' if 'STOP' in reason or 'HARD' in reason else reason)
                trades.append(dict(entry_at=p['entry_at'],exit_at=str(t),side=side,
                    quantity=q,net_usd=net,reason=reason))
                pos=None;last_exit=i
        mark=cash if pos is None else cash+pos['side']*(c-pos['entry'])*2*pos['qty']
        state=risk.mark(mark)
        if state=='SOFT_PAUSE':soft=True
        if state=='HARD_LOCKOUT':
            hard=True
            if pos is not None:pos['force']=True
        peak=max(peak,mark);maxdd=max(maxdd,(peak-mark)/peak)
    if pos is not None:
        p=pos;side=p['side'];q=p['qty'];xp=float(m.close.iloc[-1])-side*slip
        gross=(xp-p['entry'])*side*2*q;net=gross-p['fee_paid']-side_fee*q
        cash+=gross-side_fee*q
        trades.append(dict(entry_at=p['entry_at'],exit_at=str(m.index[-1]),side=side,
            quantity=q,net_usd=net,reason='WINDOW_END'))
    return dict(trades=trades,net_usd=cash-E0,ending_equity_usd=cash,
        return_pct=100*(cash/E0-1),max_drawdown_pct=100*maxdd,
        max_quantity=max_qty,max_margin_fraction_of_initial=max_margin,
        soft_triggered=soft,hard_triggered=hard,blocked=dict(blocked))

def run(signals_dir,out,margin):
    src=Path(signals_dir).expanduser().resolve()
    meta=json.loads((src/'signal_matrix_report.json').read_text())
    if meta.get('status')!='WORK13_WORK14_28DAY_SIGNALS_EXPORTED' or meta.get('failed_cases'):
        raise ValueError('FROZEN_MODEL_SIGNAL_REPLAY_INCOMPLETE')
    a=pd.Timestamp(meta['window_start']);z=pd.Timestamp(meta['window_end'])
    if z-a!=pd.Timedelta(days=28):raise ValueError('REQUIRES_28_DAYS')
    raw=pd.read_pickle(src/'features/cache/minute.pkl')
    minute=raw[(raw.index>=a)&(raw.index<z)].copy()
    sig=pd.read_csv(src/'model_signal_matrix.csv')
    if len(minute)<500 or sig.empty:raise ValueError('RESEARCH_DATA_MISSING')
    dest=Path(out).expanduser().resolve()
    if ROOT==dest or ROOT in dest.parents:raise ValueError('RESEARCH_OUTPUT_OUTSIDE_REPO')
    dest.mkdir(parents=True,exist_ok=True)
    if (dest/'summary.json').exists():raise FileExistsError('REPORT_EXISTS')
    reports=[];ledger=[]
    for case,g in sig.groupby('case_id'):
        for cm in (1,2,4):
            q=replay(minute,g,cm,margin)
            for tr in q.pop('trades'):ledger.append(dict(case_id=case,cost_multiplier=cm,**tr))
            reports.append(dict(case_id=case,cost_multiplier=cm,
                trades=sum(1 for t in ledger if t['case_id']==case and t['cost_multiplier']==cm),**q))
        print('CASE_BACKTESTED',case,flush=True)
    pd.DataFrame(ledger).to_csv(dest/'trades.csv',index=False)
    pd.DataFrame(reports).drop(columns=['blocked']).to_csv(dest/'comparison.csv',index=False)
    report={'status':'WORK13_WORK14_28DAY_RESEARCH_ACCOUNT_REPLAY',
      'initial_equity_usd':E0,'window_start':str(a),'window_end':str(z),
      'scenarios':len(reports),'model_cases_with_signals':len(set(sig.case_id)),
      'assumed_margin_per_contract_usd':margin,
      'cost_4x_best':sorted([r for r in reports if r['cost_multiplier']==4],
                          key=lambda x:-x['net_usd'])[:10],
      'approved':False,'execution_permitted':False,
      'limitations':['ONLY_SIGNALING_CASES','NO_CROSS_MODEL_PORTFOLIO_AGGREGATION',
        'MARGIN_2000_RESEARCH_ASSUMPTION_NOT_REAL_BROKER',
        'NQ_CONTINUOUS_MNQ_PROXY_ROLL_UNVERIFIED',
        'NO_REAL_BID_ASK_OR_GAP_LIQUIDITY',
        'WITHIN_MINUTE_STOP_FIRST_NO_INTRABAR_SEQUENCE',
        'NEWS_MACRO_PIT_ASSUMED_NOT_VERIFIED',
        'EXPOSED_2025_NOT_INDEPENDENT']}
    (dest/'summary.json').write_text(json.dumps(report,indent=2))
    return report
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--signals',required=True)
    p.add_argument('--out',required=True);p.add_argument('--margin',type=float,default=2000.)
    x=p.parse_args()
    print(json.dumps(run(x.signals,x.out,x.margin),indent=2))
