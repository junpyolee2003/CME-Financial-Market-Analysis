"""Append-only local forward predictions. No network, orders, future scheduling.

Freeze before new observations; labels are accepted only after prediction/exit.
This is a research evidence ledger, not proof of provider clock correctness.
"""
import json,sqlite3
from datetime import datetime,timezone,timedelta
from .portable import core_predict,core_digest
from .exposure import ARCHIVE_FRONTIER,assert_unexposed,reserve_global
from ..contract import timestamp

class ForwardLedger:
    def __init__(self,path):
        self.path=str(path)
        with sqlite3.connect(path) as db:
            db.executescript('CREATE TABLE IF NOT EXISTS freeze(id INTEGER PRIMARY KEY CHECK(id=1),at TEXT,plan TEXT,model TEXT);'
                'CREATE TABLE IF NOT EXISTS predictions(at TEXT PRIMARY KEY,payload TEXT,recorded TEXT);'
                'CREATE TABLE IF NOT EXISTS outcomes(at TEXT PRIMARY KEY,payload TEXT,recorded TEXT);'
                'CREATE TABLE IF NOT EXISTS snapshots(at TEXT PRIMARY KEY,payload TEXT);'
                'CREATE TABLE IF NOT EXISTS freeze_detail(id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT);'
                'CREATE TABLE IF NOT EXISTS horizon_outcomes(at TEXT,horizon INTEGER,payload TEXT,recorded TEXT,PRIMARY KEY(at,horizon));')
        with sqlite3.connect(self.path) as db:
            for table in ('freeze','freeze_detail','predictions','snapshots','outcomes','horizon_outcomes'):
                for action in ('UPDATE','DELETE'):
                    db.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'SEALED_FORWARD_IMMUTABLE'); END")
    def freeze(self,bundle,plan,*,clock=None):
        now=clock or datetime.now(timezone.utc)
        if now<=timestamp(ARCHIVE_FRONTIER):raise ValueError('FREEZE_MUST_FOLLOW_ALL_EXAMINED_ARCHIVE')
        if bundle.get('execution_permitted') is not False or bundle.get('release_status')!='RESEARCH':raise ValueError('RESEARCH_ONLY')
        if core_digest({k:v for k,v in bundle.items() if k!='model_hash'})!=bundle.get('model_hash'):raise ValueError('MODEL_HASH_MISMATCH')
        with sqlite3.connect(self.path) as db:
            db.execute('INSERT INTO freeze VALUES(1,?,?,?)',(now.isoformat(),core_digest(plan),core_digest(bundle)))
            db.execute('INSERT INTO freeze_detail VALUES(1,?)',(json.dumps({'plan':plan,'model_hash':bundle['model_hash'],'horizon_minutes':bundle['horizon_minutes'],'research_approved':False,'registry_approved':False,'execution_permitted':False},sort_keys=True),))
    def record(self,bundle,features,*,clock=None):
        now=clock or datetime.now(timezone.utc);decision=timestamp(features['decision_time_utc'])
        with sqlite3.connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE');f=db.execute('SELECT at,model FROM freeze').fetchone()
            if not f or core_digest(bundle)!=f[1]:raise ValueError('FROZEN_MODEL_REQUIRED')
            if not timestamp(f[0])<decision<=now or now-decision>timedelta(seconds=60):raise ValueError('FORWARD_BACKFILL_OR_STALE_DECISION')
            # Forward collection needs MEASURED receipt, unlike retrospective study.
            if not features.get('provenance'):raise ValueError('MEASURED_RECEIPT_REQUIRED')
            for p in features['provenance'].values():
                if p.get('availability_basis')!='MEASURED_RECEIPT' or not p.get('received_at') or timestamp(p['received_at'])>decision:raise ValueError('MEASURED_RECEIPT_REQUIRED')
            p=core_predict(bundle,features)
            db.execute('INSERT INTO snapshots VALUES(?,?)',(decision.isoformat(),json.dumps(features,sort_keys=True)))
            db.execute('INSERT INTO predictions VALUES(?,?,?)',(decision.isoformat(),json.dumps(p,sort_keys=True),now.isoformat()))
            return p
    def outcome(self,row,*,clock=None):
        now=clock or datetime.now(timezone.utc);assert_unexposed([row]);at=timestamp(row['decision_time_utc']).isoformat()
        with sqlite3.connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE');p=db.execute('SELECT payload,recorded FROM predictions WHERE at=?',(at,)).fetchone()
            if not p:raise ValueError('PRERECORDED_FORWARD_PREDICTION_REQUIRED')
            labels=row['labels']
            if not labels or any(h not in ('5','15','60') for h in labels):raise ValueError('SUPPORTED_HORIZON_REQUIRED')
            snapshot=db.execute('SELECT payload FROM snapshots WHERE at=?',(at,)).fetchone()
            features=json.loads(snapshot[0]) if snapshot else {}
            start=timestamp(features.get('bar_close_time_utc',row['decision_time_utc']))
            for h,l in labels.items():
                if timestamp(l.get('label_start_utc',row['decision_time_utc']))!=start or timestamp(l['label_end_utc'])-start!=timedelta(minutes=int(h)):raise ValueError('FORWARD_TARGET_CLOCK_MISMATCH')
                if now<timestamp(at)+timedelta(minutes=int(h)):raise ValueError('OUTCOME_NOT_MATURE_OR_POSTDICTED')
                if features.get('mnq_contract') and (l.get('contract')!=features['mnq_contract'] or l.get('entry_price')!=features.get('decision_price')):raise ValueError('FORWARD_CONTRACT_OR_ENTRY_MISMATCH')
                if l.get('available_at_utc') and timestamp(l['available_at_utc'])>now:raise ValueError('OUTCOME_RECEIPT_NOT_AVAILABLE')
            end=max(timestamp(l['label_end_utc']) for l in labels.values())
            if not timestamp(p[1])<end<=now:raise ValueError('OUTCOME_NOT_MATURE_OR_POSTDICTED')
            db.execute('INSERT INTO outcomes VALUES(?,?,?)',(at,json.dumps(row['labels'],sort_keys=True),now.isoformat()))
    def outcome_horizon(self,row,horizon,*,clock=None):
        """Append each matured horizon independently; never correct a sealed result."""
        now=clock or datetime.now(timezone.utc);h=int(horizon)
        if h not in (5,15,60) or str(h) not in row['labels']:raise ValueError('SUPPORTED_HORIZON_REQUIRED')
        assert_unexposed([row]);at=timestamp(row['decision_time_utc']);label=row['labels'][str(h)]
        with sqlite3.connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE');record=db.execute('SELECT payload,recorded FROM predictions WHERE at=?',(at.isoformat(),)).fetchone()
            snap=db.execute('SELECT payload FROM snapshots WHERE at=?',(at.isoformat(),)).fetchone()
            if not record or not snap:raise ValueError('PRERECORDED_FORWARD_PREDICTION_REQUIRED')
            detail=json.loads(db.execute('SELECT payload FROM freeze_detail').fetchone()[0])
            if detail['horizon_minutes']!=h:raise ValueError('FROZEN_HORIZON_MISMATCH')
            features=json.loads(snap[0]);end=timestamp(label['label_end_utc']);start=timestamp(label['label_start_utc'])
            if end-start!=timedelta(minutes=h) or start!=timestamp(features.get('bar_close_time_utc',features['decision_time_utc'])):raise ValueError('FORWARD_TARGET_CLOCK_MISMATCH')
            if not timestamp(record[1])<end<=now or now<at+timedelta(minutes=h):raise ValueError('OUTCOME_NOT_MATURE_OR_POSTDICTED')
            if label.get('contract')!=features.get('mnq_contract') or features.get('mnq_contract')!='MNQZ26':raise ValueError('EXACT_FROZEN_MNQ_CONTRACT_REQUIRED')
            if label['entry_price']!=features.get('decision_price'):raise ValueError('FORWARD_ENTRY_PRICE_MISMATCH')
            if not label.get('available_at_utc') or timestamp(label['available_at_utc'])>now:raise ValueError('OUTCOME_RECEIPT_NOT_AVAILABLE')
            db.execute('INSERT INTO horizon_outcomes VALUES(?,?,?,?)',(at.isoformat(),h,json.dumps(label,sort_keys=True),now.isoformat()))

    def status(self):
        with sqlite3.connect(self.path) as db:
            return dict(predictions=db.execute('SELECT COUNT(*) FROM predictions').fetchone()[0],outcomes=db.execute('SELECT COUNT(*) FROM outcomes').fetchone()[0],
                matured_horizon_outcomes=db.execute('SELECT COUNT(*) FROM horizon_outcomes').fetchone()[0],
                status='FORWARD_EVALUATION_PREPARED_NOT_VALIDATED',execution_permitted=False)

if __name__=='__main__':
    import argparse
    from pathlib import Path
    p=argparse.ArgumentParser(description='Local file-only forward research ledger; no external services')
    p.add_argument('operation',choices=['freeze','record','outcome','status']);p.add_argument('--ledger',required=True)
    p.add_argument('--model');p.add_argument('--plan');p.add_argument('--input');args=p.parse_args()
    ledger=ForwardLedger(args.ledger)
    def read(path):return json.loads(Path(path).read_text())
    if args.operation=='freeze':ledger.freeze(read(args.model),read(args.plan))
    elif args.operation=='record':ledger.record(read(args.model),read(args.input))
    elif args.operation=='outcome':ledger.outcome(read(args.input))
    print(json.dumps(ledger.status()))
