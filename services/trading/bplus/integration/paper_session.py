"""Bounded local paper lifecycle around the existing ManagedRuntime/FakeBroker.

The research request is evaluated only after old orders and protective exits.
No desktop plugin, network broker or external paper-account API is imported.
Unfinished steps require review; they are never blindly resubmitted on restart.
"""
from datetime import timedelta
import json
from threading import RLock
from .runtime import evaluate, bars_payload
from ..quant.contract import timestamp
from ..validation import content_hash
from ..w2.coordinator import ManagedRuntime
from ..w2.storage import StorageBlocked


def paper_view(value):
    """Pure CodeNode-compatible projection; no order command in this contract."""
    if value.get('version') != 'work8.paper.result.v1' or value.get('execution_permitted') is not False:
        raise ValueError('LOCAL_PAPER_RESULT_REQUIRED')
    snap = value['snapshot']
    return {'mode': 'LOCAL_FAKE_ONLY', 'request_id': value['request_id'],
        'price_calculated': value['research']['STRATEGY_READINESS']['PRICE_TECHNICAL']['calculation_enabled'],
        'news_state': value['research']['DATA_HEALTH']['news_state'],
        'fake_order_status': value['research'].get('fake_order_status'),
        'position_quantity': snap['position']['quantity'] if snap['position'] else 0,
        'working_orders': len(snap['working_orders']), 'fills': len(snap['fills']),
        'equity_usd': snap['equity_usd'], 'pnl_usd': snap['equity_usd']-snap['state']['starting_equity'],
        'reconciled': snap['reconciled'], 'execution_permitted': False}


class PaperSession:
    def __init__(self, path, *, now, initialize=False, owner='work8-paper', role='RETROSPECTIVE'):
        self.lock = RLock()
        self.runtime = ManagedRuntime(path, role=role, owner=owner, now=now,
            initialize=initialize, lease_seconds=600, risk_fraction=.001,
            source_hash='work8.local.paper.v1', model_policy_hash='WORK7_PRICE_RULES_NO_MODEL_APPROVAL')
        initial_digest = self._ledger_digest() if initialize else None
        with self.runtime.broker.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS work8_paper_steps(id TEXT PRIMARY KEY,input_hash TEXT,status TEXT,result TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS work8_paper_seal(id INTEGER PRIMARY KEY CHECK(id=1),digest TEXT)')
            if initialize:
                db.execute('INSERT INTO work8_paper_seal VALUES(1,?)',(initial_digest,))
        self._verify()

    def _ledger_digest(self):
        # Full financial tables, including rows outside the bounded UI snapshot.
        # Owner lease and heartbeats are deliberately excluded: they change on
        # an orderly restart without changing orders, fills or account state.
        with self.runtime.broker.db() as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            names = ('paper_state','paper_orders','paper_equity','paper_events',
                'bplus_fills','bplus_consumed','bplus_research_requests')
            values = {name:db.execute(f'SELECT * FROM {name} ORDER BY rowid').fetchall()
                for name in names if name in tables}
        return content_hash(values)

    def _verify(self):
        self.runtime._check_storage_identity()
        with self.runtime.broker.db() as db:
            if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise StorageBlocked('PAPER_LEDGER_INTEGRITY')
            seal = db.execute('SELECT digest FROM work8_paper_seal WHERE id=1').fetchone()
            unfinished = db.execute("SELECT COUNT(*) FROM work8_paper_steps WHERE status!='DONE'").fetchone()[0]
        if unfinished:
            raise StorageBlocked('PAPER_UNFINISHED_STEP_REVIEW_NO_RESUBMIT')
        if not seal or seal[0] != self._ledger_digest():
            raise StorageBlocked('PAPER_STATE_SEAL_MISMATCH')

    def step(self, history, *, now, request_id, news=None, submit=False):
        now = timestamp(now) if isinstance(now,str) else now
        if type(submit) is not bool:
            raise ValueError('EXPLICIT_BOOLEAN_FAKE_SUBMISSION_REQUIRED')
        if not isinstance(request_id,str) or not 1 <= len(request_id) <= 110:
            raise ValueError('BOUNDED_PAPER_REQUEST_ID_REQUIRED')
        history = tuple(history)
        digest = content_hash({'history':bars_payload(history),'news':news,'submit':submit})
        with self.lock:
            self._verify()
            b = self.runtime.broker
            with b.db() as db:
                old = db.execute('SELECT input_hash,result FROM work8_paper_steps WHERE id=?',(request_id,)).fetchone()
                if old:
                    if old[0] != digest:
                        raise ValueError('PAPER_REQUEST_PAYLOAD_CONFLICT')
                    return json.loads(old[1])
            if not history or not 0 <= (now-history[-1].close_time).total_seconds() <= 60:
                raise ValueError('CONTEMPORANEOUS_COMPLETED_PRICE_REQUIRED')
            if history[-1].close_time.minute%5 or history[-1].close_time.second or history[-1].close_time.microsecond:
                raise ValueError('COMPLETED_FIVE_MINUTE_BAR_REQUIRED')
            validation = evaluate(history,contract=self.runtime.contract,asof=now.isoformat())
            if not validation['DATA_HEALTH']['price_processed']:
                raise ValueError('INVALID_PRICE_HISTORY')
            self.runtime.heartbeat(now)
            with b.db() as db:
                last = b.get(db,'last_bar')
                if last and history[-1].close_time <= timestamp(last):
                    raise ValueError('PAPER_BAR_ALREADY_PROCESSED_USE_ORIGINAL_REQUEST')
                db.execute('INSERT INTO work8_paper_steps VALUES(?,?,?,NULL)',(request_id,digest,'STARTED'))
            # Existing broker code is idempotent per completed bar; OCO comes
            # before analysis and remains active when optional news is absent.
            b.on_bar(history[-1])
            research = self.runtime.engine.research_cycle(now,history,contract=self.runtime.contract,
                mode='OFFLINE_PAPER',news=news,offline_submit=submit,request_id='paper-'+request_id if submit else None)
            snap = b.snapshot()
            result = {'version':'work8.paper.result.v1','request_id':request_id,
                'research':research,'snapshot':snap,'execution_permitted':False,
                'external_account_connected':False,'desktop_executor_verified':False}
            result['view'] = paper_view(result)
            ledger_digest = self._ledger_digest()
            with b.db() as db:
                b.check_fence(db,now)
                db.execute("UPDATE work8_paper_steps SET status='DONE',result=? WHERE id=?",
                    (json.dumps(result,sort_keys=True,allow_nan=False),request_id))
                db.execute('UPDATE work8_paper_seal SET digest=? WHERE id=1',(ledger_digest,))
            return result
