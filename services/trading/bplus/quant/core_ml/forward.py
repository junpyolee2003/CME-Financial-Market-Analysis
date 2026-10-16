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
                'CREATE TABLE IF NOT EXISTS outcomes(at TEXT PRIMARY KEY,payload TEXT,recorded TEXT);')
    def freeze(self,bundle,plan,*,clock=None):
        now=clock or datetime.now(timezone.utc)
        if now<=timestamp(ARCHIVE_FRONTIER):raise ValueError('FREEZE_MUST_FOLLOW_ALL_EXAMINED_ARCHIVE')
        if bundle.get('execution_permitted') is not False:raise ValueError('RESEARCH_ONLY')
        with sqlite3.connect(self.path) as db:db.execute('INSERT INTO freeze VALUES(1,?,?,?)',(now.isoformat(),core_digest(plan),core_digest(bundle)))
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
            db.execute('INSERT INTO predictions VALUES(?,?,?)',(decision.isoformat(),json.dumps(p,sort_keys=True),now.isoformat()))
            return p
    def outcome(self,row,*,clock=None):
        now=clock or datetime.now(timezone.utc);assert_unexposed([row]);at=timestamp(row['decision_time_utc']).isoformat()
        with sqlite3.connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE');p=db.execute('SELECT payload,recorded FROM predictions WHERE at=?',(at,)).fetchone()
            if not p:raise ValueError('PRERECORDED_FORWARD_PREDICTION_REQUIRED')
            end=max(timestamp(l['label_end_utc']) for l in row['labels'].values())
            if not timestamp(p[1])<end<=now:raise ValueError('OUTCOME_NOT_MATURE_OR_POSTDICTED')
            db.execute('INSERT INTO outcomes VALUES(?,?,?)',(at,json.dumps(row['labels'],sort_keys=True),now.isoformat()))
    def status(self):
        with sqlite3.connect(self.path) as db:
            return dict(predictions=db.execute('SELECT COUNT(*) FROM predictions').fetchone()[0],outcomes=db.execute('SELECT COUNT(*) FROM outcomes').fetchone()[0],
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
