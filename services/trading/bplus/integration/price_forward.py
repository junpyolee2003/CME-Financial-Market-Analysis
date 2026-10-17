"""Prospective price-rule evaluation; no model fitting or broker operations.

Reuse Work7 price hypotheses and W1 signed MNQ cost/metric functions. Unlike
the existing ML ForwardLedger this ledger freezes a PRICE rule, not a model.
Every signal is saved on measured arrival, before any later outcome bar. The
old ML ForwardLedger and training archive barrier remain unchanged.
"""
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
import json
import math
from pathlib import Path
import sqlite3
from statistics import mean
from .runtime import evaluate, bars_payload
from .files import parse_bars
from ..validation import content_hash
from ..quant.contract import timestamp
from ..quant.core_ml.exposure import ARCHIVE_FRONTIER
from ..w1.research import directional_net_pnl, metrics

VERSION = 'work8.price.forward.v1'
ROOT = Path(__file__).resolve().parents[4]
PIN_PATHS = ('services/trading/bplus/integration/price_forward.py',
    'services/trading/bplus/integration/runtime.py','services/trading/bplus/integration/files.py',
    'services/trading/bplus/technical.py','services/trading/core.py',
    'services/trading/bplus/w1/research.py','services/trading/bplus/integration/gold_feed.py',
    'services/trading/bplus/validation.py','services/trading/bplus/quant/contract.py',
    'services/trading/bplus/news_bridge/gold.py','services/trading/bplus/news_bridge/numeric.py')


def code_pins():
    import hashlib
    return {p: hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in PIN_PATHS}


def now_utc():
    return datetime.now(timezone.utc)


class PriceForward:
    def __init__(self, path, *, clock=now_utc):
        self.path = Path(path); self.clock = clock
        if self.path.is_symlink() or not self.path.is_file():
            raise ValueError('EXISTING_FROZEN_FORWARD_LEDGER_REQUIRED')
        self._records()  # integrity, policy and executable pins checked on open

    def connect(self):
        db = sqlite3.connect(self.path.resolve().as_uri()+'?mode=rw', uri=True)
        db.execute('PRAGMA synchronous=FULL')
        return db

    @classmethod
    def freeze(cls, path, *, context, contract, source_commit, exposure, clock=now_utc):
        import re
        if not re.fullmatch('[a-f0-9]{40}', source_commit):
            raise ValueError('SOURCE_COMMIT_REQUIRED')
        if not isinstance(exposure, dict) or timestamp(exposure['through_utc']) < timestamp(ARCHIVE_FRONTIER):
            raise ValueError('ALL_EXAMINED_DATA_FRONTIER_REQUIRED')
        if not exposure.get('sources'):
            raise ValueError('EXPOSURE_SOURCES_REQUIRED')
        at = clock()
        if at <= timestamp(exposure['through_utc']):
            raise ValueError('FREEZE_MUST_FOLLOW_EXPOSED_DATA')
        bars = parse_bars(context, contract=contract, asof=at.isoformat())
        if len(bars) > 200 or len(bars) < 35:
            raise ValueError('35_TO_200_CONTEXT_BARS_REQUIRED')
        if bars[-1].close_time > timestamp(exposure['through_utc']):
            raise ValueError('CONTEXT_MUST_BE_INCLUDED_IN_EXPOSURE_FRONTIER')
        policy = {'version': VERSION, 'frozen_at': at.isoformat(), 'source_commit': source_commit,
            'code_pins': code_pins(), 'contract': contract, 'context': bars_payload(bars),
            'exposure': exposure, 'exposure_hash': content_hash(exposure),
            'rule': 'WORK7_FIRST_CANDIDATE_ONLY_IF_ALL_SIDES_AGREE', 'news_rule': 'SAME_PRICE_SIGNAL_CONFIRMED_BY_RECEIVED_NEWS',
            'execution': 'FIRST_5M_OPEN_AT_OR_AFTER_MEASURED_SIGNAL_RECEIPT_ONE_CONTRACT_STOP_FIRST_15M_EXIT',
            'stop_atr': 1.5, 'target_atr': 3, 'cost_multiples': [1,2,4],
            'commission_usd_per_side': 1, 'slippage_ticks_per_side': 1,
            'initial_equity_usd': 100000, 'max_receipt_delay_seconds': 60,
            'minimum_evaluation': {'bars': 1000, 'trades': 100, 'sessions': 20},
            'baselines': ['NO_TRADE','SMA20_DIRECTION'], 'execution_permitted': False,
            'performance_approved': False, 'custody_independently_verified': False}
        path = Path(path); path.touch(mode=0o600, exist_ok=False)
        with sqlite3.connect(path) as db:
            db.execute('PRAGMA synchronous=FULL')
            db.execute('CREATE TABLE policy(id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT,digest TEXT)')
            db.execute('CREATE TABLE observations(seq INTEGER PRIMARY KEY,at TEXT UNIQUE,payload TEXT,digest TEXT)')
            db.execute('INSERT INTO policy VALUES(1,?,?)',(json.dumps(policy,sort_keys=True),content_hash(policy)))
            for table in ('policy','observations'):
                for action in ('UPDATE','DELETE'):
                    db.execute(f"CREATE TRIGGER {table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'SEALED_FORWARD_IMMUTABLE'); END")
        return cls(path, clock=clock)

    def _records(self):
        with self.connect() as db:
            if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise ValueError('FORWARD_LEDGER_CORRUPT')
            row = db.execute('SELECT payload,digest FROM policy WHERE id=1').fetchone()
            policy = json.loads(row[0])
            if content_hash(policy) != row[1] or policy['code_pins'] != code_pins():
                raise ValueError('FROZEN_POLICY_OR_EXECUTABLE_CHANGED')
            records = db.execute('SELECT seq,payload,digest FROM observations ORDER BY seq').fetchall()
        previous = row[1]; result = []
        for seq, raw, digest in records:
            record = json.loads(raw)
            if record['seq'] != seq or record['previous'] != previous or content_hash(record) != digest:
                raise ValueError('FORWARD_CHAIN_CORRUPT')
            result.append(record); previous = digest
        return policy, result, previous

    def observe(self, row, *, news_feed=None):
        at = self.clock(); policy, records, previous = self._records()
        contract = policy['contract']; bar = parse_bars([row], contract=contract, asof=at.isoformat())[0]
        frozen = timestamp(policy['frozen_at'])
        if (bar.close_time-timedelta(minutes=5) <= frozen or bar.close_time <= timestamp(policy['exposure']['through_utc'])
                or not 0 <= (at-bar.close_time).total_seconds() <= policy['max_receipt_delay_seconds']):
            raise ValueError('NEW_MEASURED_NONBACKFILLED_BAR_REQUIRED')
        if records and bar.close_time <= timestamp(records[-1]['bar']['close_time']):
            raise ValueError('DUPLICATE_REVERSED_OR_CORRECTED_FORWARD_BAR')
        # A restart reuses exactly the sealed history; gaps reset signal history.
        history = parse_bars(policy['context']+[r['bar'] for r in records[-200:]], contract=contract, asof=at.isoformat())
        if bar.close_time-history[-1].close_time != timedelta(minutes=5):
            history = []
        else:
            start = len(history)-1
            while start > 0 and history[start].close_time-history[start-1].close_time == timedelta(minutes=5):
                start -= 1
            history = history[start:]
        history = (history+[bar])[-200:]
        try:
            news = news_feed.snapshot(at.isoformat()) if news_feed else None
        except (OSError, ValueError, TypeError, KeyError, sqlite3.DatabaseError):
            news = {'state':'SOURCE_ERROR','events':[]}
        research = evaluate(history, contract=contract, asof=at.isoformat(), news=news)
        technical = research['technical']; proposal = research['proposal']
        sma = technical.get('ma',{}).get('20'); atr = technical.get('atr14')
        baseline = None
        if sma and atr:
            baseline = {'side': 'LONG' if bar.close > sma else 'SHORT', 'stop_points': 1.5*max(atr,.25),
                'target_points': 3*max(atr,.25)}
        slope = technical.get('ma_slope_atr',{}).get('20')
        regime = 'WARMUP' if slope is None else 'UP' if slope > .1 else 'DOWN' if slope < -.1 else 'RANGE'
        record = {'seq': len(records)+1, 'previous': previous, 'received_at': at.isoformat(),
            'bar': bars_payload([bar])[0], 'bar_hash': content_hash(row), 'regime': regime,
            'price': proposal, 'news': proposal if proposal and proposal.get('news_confirmed') else None,
            'sma20': baseline, 'news_state': research['DATA_HEALTH']['news_state'],
            'news_evidence_hash': content_hash(news) if news else None,
            'research_state_hash': research['state_hash'], 'execution_permitted': False}
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT COUNT(*) FROM observations').fetchone()[0] != len(records):
                raise ValueError('CONCURRENT_FORWARD_WRITER')
            db.execute('INSERT INTO observations VALUES(?,?,?,?)',(record['seq'],bar.close_time.isoformat(),
                json.dumps(record,sort_keys=True,allow_nan=False),content_hash(record)))
        return record

    def report(self):
        policy, records, _ = self._records()
        experiments = [_simulate(records, key, cost) for key in ('price','news','sma20','no_trade') for cost in (1,2,4)]
        sessions = len({r['bar']['close_time'][:10] for r in records})
        threshold = policy['minimum_evaluation']
        enough = len(records) >= threshold['bars'] and sessions >= threshold['sessions'] and experiments[0]['trade_count'] >= threshold['trades']
        return {'version': VERSION, 'scope': 'PROSPECTIVE_LOCAL_MEASURED_PRICE_RULES',
            'status': 'AWAITING_INDEPENDENT_REVIEW' if enough else 'INSUFFICIENT_FORWARD_OBSERVATIONS',
            'policy_hash': content_hash(policy), 'frozen_at': policy['frozen_at'], 'observations': len(records),
            'sessions_utc': sessions, 'minimum_evaluation': threshold, 'experiments': experiments,
            'news_available_observations': sum(r['news_state']=='AVAILABLE' for r in records),
            'leakage_checks': {'chronological_append_only': True, 'measured_receipt_before_signal': True,
                'future_outcome_bar_required': True, 'training_or_selection_on_forward': False,
                'exposed_archive_excluded': True, 'provider_authenticity_independently_verified': False},
            'independent_oos_accepted': False, 'performance_approved': False, 'execution_permitted': False}


def _simulate(records, key, cost):
    """Fixed one-contract research accounting, causal signals, no forced final exit.

    All paths/costs rerun the frozen protocol. Open positions are marked, and
    reported separately rather than pretending their outcome already exists.
    """
    cash = peak = 100000.; mdd = 0.; position = None; pending = None; trades = []
    previous = None
    def finish(price, at, reason):
        nonlocal cash, position
        exit_price = price-position['sign']*.25*cost
        pnl = directional_net_pnl(position['entry'],exit_price,position['sign'],1,cost)
        cash += pnl
        trades.append({'net_pnl_usd': pnl, 'quantity': 1, 'reason': reason,
            'entry_at': position['entry_at'], 'exit_at': at, 'regime': position['regime']})
        position = None
    for r in records:
        b = r['bar']; at = timestamp(b['close_time']); gap = previous is None or at-previous != timedelta(minutes=5)
        closed = False
        if position:
            sign = position['sign']
            if gap:
                finish(b['open'], b['close_time'], 'GAP_EXIT'); closed = True
            elif sign*(b['open']-position['stop']) <= 0:
                finish(b['open'], b['close_time'], 'GAP_STOP'); closed = True
            elif sign*(b['open']-position['target']) >= 0:
                finish(position['target'], b['close_time'], 'TARGET'); closed = True
        waiting = pending
        pending = None
        if waiting and (gap or at > waiting['at']+timedelta(minutes=15)):
            waiting = None
        if not position and waiting and not closed and at-timedelta(minutes=5) >= timestamp(waiting['received_at']):
            pending = waiting
            c = pending['candidate']; sign = 1 if c['side']=='LONG' else -1
            entry = b['open']+sign*.25*cost
            position = {'entry': entry, 'sign': sign, 'stop': entry-sign*c['stop_points'],
                'target': entry+sign*c['target_points'], 'expires': pending['at']+timedelta(minutes=15),
                'entry_at': (at-timedelta(minutes=5)).isoformat(), 'regime': pending['regime']}
            waiting = None
        pending = waiting
        if position:
            sign = position['sign']; adverse = b['low'] if sign==1 else b['high']; favorable = b['high'] if sign==1 else b['low']
            if sign*(adverse-position['stop']) <= 0:
                finish(position['stop'], b['close_time'], 'STOP_FIRST'); closed = True
            elif sign*(favorable-position['target']) >= 0:
                finish(position['target'], b['close_time'], 'TARGET'); closed = True
            elif at >= position['expires']:
                finish(b['close'], b['close_time'], '15M_TIME_EXIT'); closed = True
        mark = cash + ((b['close']-position['entry'])*2*position['sign']-cost if position else 0.)
        peak = max(peak,mark); mdd = max(mdd,1-mark/peak)
        if not position and not closed and pending is None and key != 'no_trade' and r[key]:
            pending = {'candidate': r[key], 'at': at, 'received_at':r['received_at'], 'regime': r['regime']}
        previous = at
    mark = cash+((records[-1]['bar']['close']-position['entry'])*2*position['sign']-cost if position else 0.)
    result = metrics(trades,mdd=mdd,ending_equity=mark)
    pnl = [t['net_pnl_usd'] for t in trades]; wins = [p for p in pnl if p>0]; losses = [-p for p in pnl if p<0]
    hours = ((timestamp(records[-1]['bar']['close_time'])-timestamp(records[0]['bar']['close_time'])).total_seconds()/3600) if len(records)>1 else 0
    result.update(strategy=key,cost_multiple=cost,return_fraction=mark/100000.-1,
        win_rate=len(wins)/len(pnl) if pnl else None,
        profit_factor=sum(wins)/sum(losses) if losses else None,
        payoff_ratio=mean(wins)/mean(losses) if wins and losses else None,
        trades_per_elapsed_hour=len(trades)/hours if hours else None, elapsed_hours=hours,
        mdd_basis='BAR_CLOSE_AND_REALIZED_FEES_NOT_INTRABAR',
        open_position={**position,'expires':position['expires'].isoformat()} if position else None, pending_signal=pending is not None,
        regime_net_pnl={regime:sum(t['net_pnl_usd'] for t in trades if t['regime']==regime) for regime in sorted({t['regime'] for t in trades})},
        regime_metrics={regime:{**metrics([t for t in trades if t['regime']==regime],mdd=None,
                ending_equity=100000.+sum(t['net_pnl_usd'] for t in trades if t['regime']==regime)),
                'scope':'DISCONTIGUOUS_TRADE_SUBSET_NO_REGIME_EQUITY_PATH'}
            for regime in sorted({t['regime'] for t in trades})},
        trades=trades, profitability_approved=False)
    return result
