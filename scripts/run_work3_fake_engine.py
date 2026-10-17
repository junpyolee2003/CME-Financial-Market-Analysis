"""Finite actual-price integration of the existing engine and W3 FakeBroker.

No model refits/inference, no account transport. Virtual historical decisions
retain actual later receipts and unverified NQ frames; every cycle must abstain.
"""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.trading.bplus.evidence.work3_market import read_bundle,frame,completed_frames
from services.trading.bplus.evidence.asof import utc,digest
from services.trading.bplus.market import Frame
from services.trading.core import Bar
from services.trading.bplus.w3.supervisor import open_runtime
from services.trading.bplus.w3.audit_verify import verify
from services.trading.bplus.w2.storage import SafeSQLite
from services.trading.bplus.w2.faults import canonical_state


def run(bundle,audit,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    objects,source=read_bundle(bundle,json.loads(Path(audit).read_text()));nq=completed_frames(frame(objects['NQZ26']))
    target=completed_frames(frame(objects['MNQZ26']))[5];points=target.to_dict('records')
    path=out/'research.sqlite3';runtime=open_runtime(path,initialize=True,role='RETROSPECTIVE',
      owner='WORK3-ACTUAL-PRICE-OFFLINE',now=utc(points[0]['decision_time_utc']),registry=(),
      lease_seconds=86400,source_hash=source['zip_sha256'],model_policy_hash=digest([]))
    decisions=[]
    try:
        for point in points:
            now=utc(point['decision_time_utc']);frames={}
            for minutes,table in nq.items():
                records=[r for r in table.to_dict('records') if utc(r['decision_time_utc'])<=now][-200:]
                if not records:continue
                bars=tuple(Bar(utc(r['decision_time_utc']),r['open'],r['high'],r['low'],r['close'],r['volume']) for r in records)
                frames['1h' if minutes==60 else str(minutes)+'m']=Frame('1h' if minutes==60 else str(minutes)+'m',bars,
                    max(r['feature_available_at_utc'] for r in records),'NQ_SINGLE_CONTRACT_UNATTESTED',
                    objects['NQZ26']['data_hash'],completed=True,roll_verified=False)
            d=runtime.engine.cycle(now,frames,{},None,regime='UNKNOWN')
            if d['quantity'] or d['side']!='FLAT' or d['selected_strategy'] is not None or d['fake_entry_eligible'] or d.get('fake_order_status'):raise AssertionError('WORK3_UNAPPROVED_ENTRY_FORBIDDEN')
            decisions.append({'at':now.isoformat(),'decision_id':d['decision_id'],'blockers':d['blockers'],'quantity':0,'strategy':'NO_TRADE'})
        snap=runtime.broker.snapshot();checkpoint=runtime.store.checkpoint()
        if snap['orders'] or snap['fills'] or snap['position'] is not None:raise AssertionError('WORK3_FAKE_ENTRY_OR_FILL_FORBIDDEN')
        if snap['account_risk']['initial_equity']!=100000.:raise AssertionError('WORK3_E0_CHANGED')
        runtime.store.backup_snapshot(out/'snapshot.sqlite3')
    finally:runtime.store.close()
    chain=verify(str(path)+'.audit.jsonl')
    if chain['unclosed_transactions']:raise AssertionError('WORK3_UNCLOSED_LEDGER_TRANSACTIONS')
    # All writer handles are closed before independent SQLite readers. Never
    # open a second raw SQLite descriptor in the lifetime writer process.
    original=canonical_state(path)
    restored=SafeSQLite.restore_snapshot(out/'snapshot.sqlite3',out/'restored.sqlite3',review_approved=True)
    restored_state=canonical_state(out/'restored.sqlite3')
    if digest(original)!=digest(restored_state):raise AssertionError('WORK3_SNAPSHOT_STATE_MISMATCH')
    r={'version':'work3.actual.price.fake.integration.v1','source_zip_sha256':source['zip_sha256'],
      'scope':'REAL_BACKFILL_VIRTUAL_HISTORICAL_CLOCK_NOT_FORWARD_OR_HOST_DURABILITY',
      'cycles':len(decisions),'no_trade':len(decisions),'decision_hash':digest(decisions),'orders':0,'fills':0,
      'new_model_fits':0,'model_inferences':0,'approved_models':0,'approved_strategies':0,
      'checkpoint':checkpoint,'audit_chain':chain,'snapshot_state_equal':True,'restore_integrity':restored.integrity(),
      'E0':snap['account_risk']['initial_equity'],'G_INT3':'BLOCKED','external_requests':0,
      'account_requests':0,'external_orders':0,'execution_permitted':False}
    r['report_hash']=digest(r);(out/'receipt.json').write_text(json.dumps(r,indent=2)+'\n')
    (out/'decisions.json').write_text(json.dumps(decisions,indent=2)+'\n');return r


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--zip',required=True);p.add_argument('--audit',default='docs/competition2026/work3/ls_nq_mnq_sanitized_audit_2026-10-17.json');p.add_argument('--out',required=True);a=p.parse_args()
    print(json.dumps(run(a.zip,a.audit,a.out),indent=2))
