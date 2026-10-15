"""Read-only B+ monitor. Never initializes a broker or approves a source."""
from pathlib import Path
from datetime import datetime,timezone
import json,os,sqlite3,csv
from ..core import Bar
from .technical import features
from .weekly import governor
from ..data import utc
ROOT=Path(__file__).resolve().parents[3]


def status():
    now=datetime.now(timezone.utc)
    result={'version':'2.0.0','mode':'RESEARCH_ONLY','status':'NOT_STARTED','execution_permitted':False,
            'broker_mutations_enabled':False,'stage1':'BLOCKED','account_risk':None,'position':None,'decision':None,
            'weekly':governor([],now),'approved_real_strategies':0,'registry':[],
            'source_freshness':{},'events':[],'technical_daily':None,'equity_usd':None,'return_fraction':None,'mdd_fraction':None,
            'blockers':['STAGE1_BLOCKED','NO_APPROVED_REAL_STRATEGY','RULE_UNVERIFIED','ACTUAL_NQ_MNQ_BRIDGE_UNVERIFIED','EXTERNAL_TRANSPORT_LOCKED'],
            'hosting_verified':False,'lease_scope':'SHARED_SQLITE_ONLY_NOT_DISTRIBUTED','profitability_validated':False}
    try:
        from .context import context_snapshot
        result['axis1_context']=context_snapshot(now)
    except (ImportError,ValueError,KeyError,OSError) as exc:
        result['axis1_context']={'status':'UNAVAILABLE','error_type':type(exc).__name__,'trade_eligible':False}
    raw=ROOT/'data/raw/yfinance/NQ_F_continuous_aux.csv'
    if raw.is_file():
        try:
            with raw.open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))[-250:]
            bars=[]
            for r in rows:
                t=utc(r['date']+'T23:59:59+00:00')
                if t>=now:continue
                bars.append(Bar(t,*(float(r[c]) for c in ('Open','High','Low','Close','Volume'))))
            result['technical_daily']={'source_role':'AUXILIARY_CONTINUOUS_MARKET_CONTEXT','pit_verified':False,
                                       'timestamp_semantics':'OBSERVATION_DATE_LABEL_NOT_VERIFIED_CLOSE_OR_AVAILABILITY','availability_verified':False,'proxy_is_actual_mnq':False,'features':features(bars),
                                       'usage':'DESCRIPTIVE_ONLY_NOT_EXECUTION_INPUT','file':str(raw.relative_to(ROOT))}
        except (ValueError,KeyError):result['technical_daily']={'status':'INVALID_AUXILIARY_FILE'}
    dbpath=Path(os.environ.get('MNQ_BPLUS_STATE_DIR','data/runtime/competition2026/bplus'))/'bplus.sqlite3'
    if not dbpath.is_file():return result
    try:
        with sqlite3.connect(dbpath.resolve().as_uri()+'?mode=ro',uri=True) as db:
            state={k:json.loads(v) for k,v in db.execute('SELECT key,value FROM paper_state')}
            fills=[json.loads(p) for p, in db.execute('SELECT payload FROM bplus_fills')]
            row=db.execute('SELECT payload FROM paper_equity ORDER BY at_utc DESC LIMIT 1').fetchone()
            equity=json.loads(row[0])['equity_usd'] if row else state['cash']
            result.update(equity_usd=equity,return_fraction=equity/state['starting_equity']-1,mdd_fraction=state['mdd'])
            result.update(status='FAKE_REPLAY_STATE',mode='FAKE_PAPER',account_risk=state['bplus_risk'],
                          position=state['position'],decision=state['bplus_last_decision'],
                          weekly=governor(fills,now),last_bar_utc=state['last_bar'],cplus_required_after=state['cplus_required_after'])
            if state['bplus_last_decision']:
                decision=state['bplus_last_decision'];result['registry']=decision['selection']['rejected']
                result['source_freshness']=decision.get('layers',{});result['events']=decision.get('events',[])
                result['snapshot_scope']=decision['provenance']['scope']
                result['snapshot_time_utc']=decision['decision_at_utc']
                result['snapshot_is_live']=False
    except (sqlite3.Error,ValueError,KeyError):result['status']='STATE_READ_ERROR';result['blockers'].append('BPLUS_STATE_INVALID')
    return result


def halt():
    """One-way authenticated API control, local FAKE v2 database only."""
    path=Path(os.environ.get('MNQ_BPLUS_STATE_DIR','data/runtime/competition2026/bplus'))/'bplus.sqlite3'
    if not path.is_file():return {'halted':False,'reason':'BPLUS_NOT_STARTED','execution_permitted':False}
    with sqlite3.connect(path.resolve().as_uri()+'?mode=rw',uri=True,timeout=10) as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute("SELECT 1 FROM paper_state WHERE key='bplus_config'").fetchone():raise ValueError('FAKE_BPLUS_STATE_REQUIRED')
        db.execute("UPDATE paper_state SET value='true' WHERE key='halted'")
        db.execute('UPDATE paper_state SET value=? WHERE key=?',(json.dumps('AUTHENTICATED_BPLUS_KILL_SWITCH'),'halt_reason'))
        db.execute("UPDATE paper_orders SET status='CANCELED' WHERE status IN ('ACKNOWLEDGED','PARTIAL')")
        db.execute('INSERT INTO paper_events(at_utc,kind,payload) VALUES(?,?,?)',(datetime.now(timezone.utc).isoformat(),'HALTED',json.dumps({'reason':'AUTHENTICATED_BPLUS_KILL_SWITCH','scope':'FAKE_ONLY'})))
    return {'halted':True,'scope':'FAKE_BPLUS_ONLY','execution_permitted':False}
