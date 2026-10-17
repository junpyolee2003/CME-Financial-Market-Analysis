"""Role-separated adapters around existing numeric, NQ and R1 collector contracts.

No source client, account credential or external execution endpoint is included.
Archive close-time assumptions never become historical measured receipts.
"""
import copy
import gzip
import json
import math
import os
from datetime import timedelta
from pathlib import Path
from .contracts import envelope, validate_envelope, timestamp, ROLES
from ..validation import content_hash
from ..quant.r1.signatures import verify_record
from ..quant.r1.collector import ALLOWED as SOURCE_RECORD_FIELDS
from ..quant.r1.nq_pipeline import run as import_nq_chain
from ..quant.contract import snapshot as numeric_snapshot
from ..quant.news import news_cells

VERSION = 'w1.data.v1'


def _scope(value, role):
    declared = value.get('dataset_role') or value.get('role')
    if declared is not None and declared != role:
        raise ValueError('W1_CROSS_ROLE_DATA_FORBIDDEN')
    if value.get('execution_permitted') not in (None, False, 'False', 'false'):
        raise ValueError('W1_DATA_EXECUTION_LOCK_REQUIRED')


def retrospective_snapshot(row, source_hash):
    """Wrap original immutable feature payload; never relabel archive receipts.

    The original hash and all collection-clock provenance remain unchanged.
    Envelope receipt/availability are null: backfill close-time hypotheses are
    useful for exploratory replay, never measured historical/PIT evidence.
    Labels are never carried into this inference envelope.
    """
    _scope(row, 'RETROSPECTIVE')
    feature = copy.deepcopy(row.get('features', row))
    _scope(feature, 'RETROSPECTIVE')
    if feature.get('all_requested_features_pit_verified') is not False or feature.get('research_approved',False) is not False:
        raise ValueError('W1_ARCHIVE_CANNOT_ASSERT_PIT_OR_APPROVAL')
    now = timestamp(row.get('decision_time_utc', feature['decision_time_utc']))
    if timestamp(feature['decision_time_utc']) != now:
        raise ValueError('W1_FEATURE_DECISION_MISMATCH')
    if 'labels' in feature: raise ValueError('W1_LABELS_FORBIDDEN_IN_FEATURES')
    if content_hash({k:v for k,v in feature.items() if k != 'feature_vector_hash'}) != feature.get('feature_vector_hash'):
        raise ValueError('W1_ORIGINAL_FEATURE_HASH_MISMATCH')
    contract = row.get('contract') or feature.get('mnq_contract')
    receipts=[]
    for name, value in feature.get('values', {}).items():
        if value is None: continue
        prov = feature.get('provenance', {}).get(name)
        if not prov: raise ValueError('W1_FEATURE_PROVENANCE_REQUIRED')
        if prov.get('contract') and prov['contract'] != contract:
            raise ValueError('W1_FEATURE_CONTRACT_MISMATCH')
        if prov.get('observation_time') and timestamp(prov['observation_time']) > now:
            raise ValueError('W1_FUTURE_OBSERVATION')
        if prov.get('role') != 'RETROSPECTIVE_NOT_PIT_VERIFIED':
            raise ValueError('W1_RETROSPECTIVE_PROVENANCE_ONLY')
        if prov.get('received_at'):receipts.append(prov['received_at'])
    return envelope('FeatureSnapshot', feature, role='RETROSPECTIVE', contract=contract,
                    decision_time_utc=now.isoformat(), source_id='R1_MNQ_ARCHIVE',
                    source_hash=source_hash, event_time_utc=now.isoformat(),
                    identity={'feature_vector_hash':feature['feature_vector_hash'],
                              'historical_receipt_verified':False,
                              'availability_basis':'BACKFILL_HYPOTHESIS',
                              'archive_collection_received_at':sorted(set(receipts))})


def _bar_payload(bar, interval_minutes):
    if type(interval_minutes) is not int or interval_minutes not in (1,5,10,15,60):
        raise ValueError('W1_SUPPORTED_MINUTE_INTERVAL_REQUIRED')
    if bar.get('interval_minutes') is not None and int(bar['interval_minutes']) != interval_minutes:
        raise ValueError('W1_BAR_INTERVAL_MISMATCH')
    values = {}
    for name in ('open','high','low','close','volume'):
        value = bar.get(name)
        if isinstance(value, bool): raise ValueError('W1_INVALID_OHLCV')
        try: value = float(value)
        except (ValueError, TypeError) as exc: raise ValueError('W1_INVALID_OHLCV') from exc
        if not math.isfinite(value): raise ValueError('W1_INVALID_OHLCV')
        values[name] = value
    if min(values[n] for n in ('open','high','low','close')) <= 0 or values['volume'] < 0 or values['volume'] % 1:
        raise ValueError('W1_INVALID_OHLCV')
    if values['high'] < max(values[n] for n in ('open','close','low')) or values['low'] > min(values[n] for n in ('open','close','high')):
        raise ValueError('W1_INVALID_OHLCV')
    if any(abs(values[n]*4-round(values[n]*4)) > 1e-8 for n in ('open','high','low','close')):
        raise ValueError('W1_ACTUAL_MNQ_TICK_REQUIRED')
    close = timestamp(bar.get('bar_close_time_utc') or bar.get('close_time_utc') or bar.get('decision_time_utc'))
    if close.second or close.microsecond or close.minute % interval_minutes:
        raise ValueError('W1_COMPLETED_BAR_GRID_REQUIRED')
    completed = bar.get('complete', bar.get('completed'))
    if completed is not None and completed is not True:
        raise ValueError('W1_COMPLETED_BAR_REQUIRED')
    if completed is None and str(bar.get('input_bars')) != str(interval_minutes):
        raise ValueError('W1_COMPLETED_BAR_REQUIRED')
    return {**values, 'bar_close_time_utc': close.isoformat(),
            'interval_minutes': interval_minutes, 'interval':str(interval_minutes)+'m',
            'event_type':'BAR', 'kind':'BAR', 'complete': True, 'completed':True,
            'source_segment_id':bar.get('segment_id'),
            'revision':0 if bar.get('revision') in (None,0,'0','FIRST_SEEN_UNCONFLICTED') else bar['revision']}


def market_event_from_bar(bar, role, source_hash, *, source_id='MNQ_ARCHIVE',
                          received_at_utc=None, decision_time_utc=None,
                          session_id=None, interval_minutes=1):
    """Historical and synthetic adapters; real Forward must use signed adapter.

    A historical archive receipt is retained as archive_received_at only. No
    historical receipt/availability is invented from the completed-close clock.
    """
    if role == 'SEALED_FORWARD': raise ValueError('W1_USE_AUTHENTICATED_FORWARD_ADAPTER')
    _scope(bar, role)
    payload = _bar_payload(bar, interval_minutes)
    at = payload['bar_close_time_utc']
    decision = decision_time_utc or at
    payload.update(version=VERSION, validation_state='STRUCTURE_VALID_NOT_PIT_CERTIFIED',
                   provider_published_at=bar.get('provider_published_at') or bar.get('published_at') or None,
                   retrospective_assumed_available_at=bar.get('available_at') if role=='RETROSPECTIVE' else None,
                   session_id=session_id or bar.get('session_date'),
                   archive_received_at=bar.get('received_at') if role == 'RETROSPECTIVE' else None,
                   source_quality='RETROSPECTIVE_NOT_PIT_VERIFIED' if role == 'RETROSPECTIVE' else 'SYNTHETIC_QA_ONLY',
                   dataset_role=role, execution_permitted=False)
    measured = received_at_utc if role == 'SYNTHETIC_QA' else None
    return envelope('MarketEvent', payload, role=role, contract=bar['contract'],
                    source_id=source_id, source_hash=source_hash,
                    decision_time_utc=decision, event_time_utc=at,
                    received_at_utc=measured, available_at_utc=measured,
                    identity=content_hash({'source_id':source_id,'contract':bar['contract'],'at':at,'bar':payload}))


def signed_forward_event(record, signed_record, source, source_hash, *, decision_time_utc):
    """Re-verify original producer bytes and Collector-measured first receipt.

    Exporter signature is not exchange/licensing/PIT certification. Only an
    accepted R1 Collector row with original signed fields and measured clocks
    is eligible. Historical replay and fixture bypass cannot inflate Forward.
    """
    if source.get('fixture') is True: raise ValueError('W1_FIXTURE_IS_NOT_FORWARD')
    from ..quant.r1.collector import Collector
    from types import SimpleNamespace
    if not Collector.source_allowed(SimpleNamespace(source=source)):
        raise ValueError('W1_FORWARD_AUTHORIZED_SOURCE_REQUIRED')
    _scope(record, 'SEALED_FORWARD')
    required={'source_id','contract','bar_close_time_utc','open','high','low','close','volume','revision','complete','interval_minutes','signature_hex'}
    if not required<=set(signed_record)<=SOURCE_RECORD_FIELDS:
        raise ValueError('W1_FORWARD_SOURCE_SCHEMA')
    if not verify_record(source, signed_record): raise ValueError('W1_FORWARD_SIGNATURE_REQUIRED')
    if record.get('producer_signature_verified') is not True:
        raise ValueError('W1_COLLECTOR_AUTHENTICATION_REQUIRED')
    for key in SOURCE_RECORD_FIELDS - {'signature_hex'}:
        if key in signed_record:
            if key in ('bar_close_time_utc','provider_published_at','producer_received_at') and signed_record[key] is not None:
                equal = timestamp(record[key]) == timestamp(signed_record[key])
            else: equal = record.get(key) == signed_record[key]
            if not equal: raise ValueError('W1_SIGNED_RECORD_BINDING_MISMATCH')
    if record.get('source_id') != source.get('source_id') or record.get('contract') != 'MNQZ26':
        raise ValueError('W1_FORWARD_SOURCE_CONTRACT')
    received = record.get('received_at')
    if received is None or record.get('first_seen_at') != received:
        raise ValueError('W1_COLLECTOR_MEASURED_RECEIPT_REQUIRED')
    payload = _bar_payload(record, 1)
    close, recv, decision = [timestamp(x) for x in (payload['bar_close_time_utc'], received, decision_time_utc)]
    if not close <= recv <= decision or (recv-close).total_seconds() > source.get('max_lag_seconds',30):
        raise ValueError('W1_HISTORICAL_OR_LATE_RECORD_IS_NOT_FORWARD')
    if record.get('revision',0) != 0: raise ValueError('W1_FORWARD_REVISION_REVIEW_REQUIRED')
    if record.get('provider_published_at') and not close <= timestamp(record['provider_published_at']) <= recv:
        raise ValueError('W1_FORWARD_PUBLICATION_CLOCK')
    if record.get('producer_received_at') and timestamp(record['producer_received_at']) > recv:
        raise ValueError('W1_FORWARD_PRODUCER_CLOCK')
    if not record.get('session_date') or type(record.get('segment_id')) is not int:
        raise ValueError('W1_COLLECTOR_SESSION_REQUIRED')
    payload.update(version=VERSION, dataset_role='SEALED_FORWARD', session_id=record['session_date'],
                   provider_published_at=record.get('provider_published_at'), producer_received_at=record.get('producer_received_at'),
                   segment_id=record['segment_id'], producer_signature_verified=True,
                   provider_verified=False, validation_state='MEASURED_RESEARCH_NOT_RELEASED',
                   signed_record_hash=content_hash(signed_record), execution_permitted=False)
    return envelope('MarketEvent', payload, role='SEALED_FORWARD', contract=record['contract'],
                    decision_time_utc=decision_time_utc, source_id=source['source_id'], source_hash=source_hash,
                    received_at_utc=received, available_at_utc=received,
                    event_time_utc=payload['bar_close_time_utc'], identity=content_hash(signed_record))


class MarketEventAdapter:
    """Role-bound restartable chronological audit; gaps split accepted segments.

    The state file is a local integrity checkpoint, not distributed ownership.
    Corrections invalidate the earlier segment and do not overwrite accepted
    first observations. Consumers must discard history in tainted_segments.
    """
    def __init__(self, role, source_id, source_hash, *, state_path=None):
        if role not in ROLES: raise ValueError('W1_ROLE_ISOLATION')
        self.role, self.source_id, self.source_hash = role, source_id, source_hash
        self.path = Path(state_path) if state_path else None
        self.state = {'version':VERSION,'role':role,'source_id':source_id,'source_hash':source_hash,
                      'seen':{}, 'last':None, 'segment':0, 'tainted_segments':[], 'counts':{}}
        if self.path and self.path.exists():
            saved = json.loads(self.path.read_text())
            if saved.pop('state_hash',None) != content_hash(saved): raise ValueError('W1_ADAPTER_STATE_HASH')
            if any(saved.get(k) != self.state[k] for k in ('version','role','source_id','source_hash')):
                raise ValueError('W1_ADAPTER_ROLE_OR_SOURCE_MISMATCH')
            self.state = saved

    def _save(self):
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_name(self.path.name+'.tmp')
            temp.write_text(json.dumps({**self.state,'state_hash':content_hash(self.state)},sort_keys=True))
            os.replace(temp,self.path)

    def push(self, bar, *, interval_minutes=1, decision_time_utc=None, received_at_utc=None, session_id=None):
        event = market_event_from_bar(bar,self.role,self.source_hash,source_id=self.source_id,
                interval_minutes=interval_minutes,decision_time_utc=decision_time_utc,
                received_at_utc=received_at_utc,session_id=session_id)
        return self.push_event(event)

    def push_event(self,event):
        validate_envelope(event,kind='MarketEvent',role=self.role)
        if event['source_id'] != self.source_id or event['source_hash'] != self.source_hash:
            raise ValueError('W1_ADAPTER_SOURCE_MISMATCH')
        p=event['payload']
        checked=_bar_payload(p,p.get('interval_minutes'))
        at=timestamp(event['event_time_utc']).isoformat()
        if timestamp(checked['bar_close_time_utc'])!=timestamp(at):raise ValueError('W1_MARKET_EVENT_CLOCK_MISMATCH')
        if self.role=='SEALED_FORWARD' and (p.get('producer_signature_verified') is not True or not p.get('signed_record_hash')):
            raise ValueError('W1_AUTHENTICATED_FORWARD_EVENT_REQUIRED')
        key=event['contract']+':'+at
        content=content_hash({k:p[k] for k in ('open','high','low','close','volume','interval_minutes')})
        seen=self.state['seen'].get(key);last=self.state['last'];status='ACCEPTED';boundaries=[]
        if seen:
            if seen['hash']==content: status='DUPLICATE'
            else:
                status='QUARANTINED_CORRECTION'
                if seen['segment'] not in self.state['tainted_segments']: self.state['tainted_segments'].append(seen['segment'])
        elif last and timestamp(at)<=timestamp(last['at']): status='QUARANTINED_TIME_REGRESSION'
        else:
            if last:
                if event['contract']!=last['contract']: boundaries.append('CONTRACT_ROLL')
                if p.get('session_id')!=last['session_id']: boundaries.append('SESSION_BOUNDARY')
                if timestamp(at)-timestamp(last['at'])!=timedelta(minutes=p['interval_minutes']): boundaries.append('MISSING_OR_INTERVAL_BOUNDARY')
                if p['interval_minutes']!=last['interval_minutes']: boundaries.append('INTERVAL_BOUNDARY')
                if p.get('source_segment_id')!=last.get('source_segment_id'): boundaries.append('SOURCE_SEGMENT_BOUNDARY')
                if boundaries:self.state['segment']+=1
            if p.get('revision',0) not in (0,'0',None): status='QUARANTINED_REVISION'
            if status=='ACCEPTED':
                self.state['seen'][key]={'hash':content,'segment':self.state['segment']}
                self.state['last']={'at':at,'contract':event['contract'],'session_id':p.get('session_id'),'interval_minutes':p['interval_minutes'],'source_segment_id':p.get('source_segment_id')}
        self.state['counts'][status]=self.state['counts'].get(status,0)+1
        self._save()
        return {'version':VERSION,'status':status,'event':event if status=='ACCEPTED' else None,
                'segment_id':self.state['segment'],'boundaries':boundaries,
                'tainted_segments':list(self.state['tainted_segments']),
                'forward_countable':status=='ACCEPTED' and self.role=='SEALED_FORWARD',
                'execution_permitted':False}


def bridge_cells(cells, *, decision_time_utc, names=None, news_facts=()):
    """Reuse strict existing numeric as-of selection and canonical news dedup.

    Empty news coverage stays missing, never a fabricated neutral vector.
    The caller cannot promote a retrospective archive through this interface.
    """
    additions, audit = news_cells(news_facts,decision_time_utc)
    result = numeric_snapshot([*cells,*additions],decision_time_utc,names)
    return result, audit


def iter_archive_rows(path, *, expected_role='RETROSPECTIVE'):
    if expected_role != 'RETROSPECTIVE': raise ValueError('W1_ARCHIVE_IS_NOT_FORWARD')
    previous=None
    with gzip.open(path,'rt') as f:
        for line in f:
            if not line.strip():continue
            row=json.loads(line);_scope(row,'RETROSPECTIVE');at=timestamp(row['decision_time_utc'])
            if previous is not None and at<=previous:raise ValueError('W1_ARCHIVE_CHRONOLOGY')
            previous=at
            yield row


class ForwardEventBridge:
    """Authenticate -> existing R1 Collector -> common event; no direct feed.

    The caller supplies an independently authorized local producer record. The
    existing Collector alone measures receipt, freezes models, stores raw rows,
    checks calendars and matures outcomes. This bridge cannot convert archive
    replay into accepted live evidence. Fixture collectors are explicitly QA.
    """
    def __init__(self, collector, *, state_path=None):
        self.collector=collector
        self.fixture=collector.source.get('fixture') is True
        self.role='SYNTHETIC_QA' if self.fixture else 'SEALED_FORWARD'
        source_hash=content_hash(collector.source)
        self.adapter=MarketEventAdapter(self.role,collector.source['source_id'],source_hash,state_path=state_path)

    def observe(self,signed_record,*,now):
        status=self.collector.observe(signed_record,now=now)
        if status not in ('ACCEPTED','DUPLICATE'):
            return {'status':status,'event':None,'forward_countable':False,'execution_permitted':False}
        # Read the immutable accepted row matching this original source close.
        at=timestamp(signed_record['bar_close_time_utc'])
        record=next(r for r in reversed(self.collector.accepted()) if timestamp(r['bar_close_time_utc'])==at)
        self.collector.verify_audit()
        if self.fixture:
            event=market_event_from_bar(record,'SYNTHETIC_QA',self.adapter.source_hash,
                source_id=self.adapter.source_id,received_at_utc=record['received_at'],
                decision_time_utc=now.isoformat(),session_id=record['session_date'])
        else:
            event=signed_forward_event(record,signed_record,self.collector.source,self.adapter.source_hash,
                                       decision_time_utc=now.isoformat())
        return self.adapter.push_event(event)

    def snapshot(self,*,now,segment):
        features=self.collector.snapshot(now,segment)
        if features is None:return None
        if self.fixture:raise ValueError('W1_FIXTURE_SNAPSHOT_NOT_REAL_FORWARD')
        if not self.collector.source_allowed():raise ValueError('W1_FORWARD_AUTHORIZED_SOURCE_REQUIRED')
        accepted=[r for r in self.collector.accepted() if r['segment_id']==segment]
        if not accepted or not all(r.get('producer_signature_verified') for r in accepted):
            raise ValueError('W1_FORWARD_AUTHENTICATED_HISTORY_REQUIRED')
        self.collector.verify_audit()
        return envelope('FeatureSnapshot',features,role='SEALED_FORWARD',contract='MNQZ26',
            source_id=self.adapter.source_id,source_hash=self.adapter.source_hash,
            decision_time_utc=now.isoformat(),received_at_utc=max(r['received_at'] for r in accepted),
            available_at_utc=max(r['received_at'] for r in accepted),
            event_time_utc=features['bar_close_time_utc'],identity=features['feature_vector_hash'])

    def outcomes(self, *, now):
        """Read independent matured ledger labels, never historical replay rows."""
        import sqlite3
        if self.fixture:raise ValueError('W1_FIXTURE_OUTCOMES_NOT_REAL_FORWARD')
        self.collector.verify_audit()
        results=[]
        for h,ledger in self.collector.ledgers.items():
            with sqlite3.connect(ledger.path) as db:
                rows=db.execute('SELECT o.at,o.horizon,o.payload,o.recorded,p.payload,p.recorded '
                    'FROM horizon_outcomes o JOIN predictions p ON p.at=o.at ORDER BY o.at').fetchall()
            for at,horizon,body,recorded,pred_body,pred_recorded in rows:
                label=json.loads(body);pred=json.loads(pred_body)
                start=timestamp(label['label_start_utc']);end=timestamp(label['label_end_utc'])
                if horizon!=int(h) or end-start!=timedelta(minutes=horizon) or not timestamp(pred_recorded)<end<=timestamp(recorded)<=now or now<timestamp(at)+timedelta(minutes=horizon):
                    raise ValueError('W1_FORWARD_OUTCOME_MATURITY_INVALID')
                if pred['horizon_minutes']!=horizon or label['contract']!='MNQZ26':
                    raise ValueError('W1_FORWARD_OUTCOME_LINEAGE_INVALID')
                payload={'version':VERSION,'forecast_decision_time_utc':at,'horizon_minutes':horizon,
                    'sealed_prediction_hash':pred['prediction_hash'],'model_hash':pred['model_hash'],
                    'label':label,'recorded_at_utc':recorded,'validity':'MATURED_RESEARCH_NOT_PIT_CERTIFIED',
                    'dataset_role':'SEALED_FORWARD','execution_permitted':False}
                results.append(envelope('ForwardOutcome',payload,role='SEALED_FORWARD',contract='MNQZ26',
                    source_id=self.adapter.source_id,source_hash=self.adapter.source_hash,
                    decision_time_utc=now.isoformat(),event_time_utc=end.isoformat(),
                    received_at_utc=label['available_at_utc'],available_at_utc=recorded,
                    identity=content_hash(payload)))
        return results

    def status(self):
        return {**self.collector.status(),'bridge_version':VERSION,'bridge_role':self.role,
                'common_events_accepted':self.adapter.state['counts'].get('ACCEPTED',0),
                'source_approval_is_exchange_certification':False}


def audit_r1_inputs(base, *, source_hash):
    """Reproducible full archive-to-envelope engineering audit, no new training.

    Inputs must already have passed load_r1_package. Historical archive QA only
    supplies structural completed bars; official exchange close/session/PIT
    certification remains blocked. No payload, model or archive is modified.
    """
    import csv
    base=Path(base);feature_hashes=[];coverage={};count=0;first=last=None;archive_receipts=0;contracts=set()
    for row in iter_archive_rows(base/'study/development_rows.jsonl.gz'):
        value=retrospective_snapshot(row,source_hash);feature_hashes.append(value['envelope_hash'])
        count+=1;first=first or row['decision_time_utc'];last=row['decision_time_utc'];contracts.add(row['contract'])
        for name,v in row['features']['values'].items():
            if v is not None:coverage[name]=coverage.get(name,0)+1
        archive_receipts+=sum(bool(p.get('received_at')) and timestamp(p['received_at'])>timestamp(row['decision_time_utc']) for p in row['features']['provenance'].values())
    market={}
    for minutes in (1,5,15):
        path=base/'archive'/('mnq_'+str(minutes)+'m.csv.gz')
        adapter=MarketEventAdapter('RETROSPECTIVE','R1_MNQ_ARCHIVE',source_hash);hashes=[];rows=0
        with gzip.open(path,'rt') as f:
            for row in csv.DictReader(f):
                # Prior archive importer quarantined conflicts/unfinished rows.
                # Explicitly preserve that conditional archival provenance.
                if row.get('status')!='RETROSPECTIVE_NOT_PIT_VERIFIED' or row.get('revision')!='FIRST_SEEN_UNCONFLICTED':
                    raise ValueError('W1_ARCHIVE_PRIOR_QA_STATUS_REQUIRED')
                if minutes==1:row['complete']=True
                value=adapter.push(row,interval_minutes=minutes);rows+=1
                if value['event']:hashes.append(value['event']['envelope_hash'])
        market[str(minutes)+'m']={'input_rows':rows,'events':len(hashes),'counts':adapter.state['counts'],
            'segments':adapter.state['segment']+1,'tainted_segments':adapter.state['tainted_segments'],
            'envelopes_hash':content_hash(hashes)}
    result={'version':'w1.track_a.actual.v1','source_zip_sha256':source_hash,'feature_rows':count,
        'feature_contracts':sorted(contracts),'first_feature_utc':first,'last_feature_utc':last,
        'feature_envelopes_hash':content_hash(feature_hashes),'original_payload_hashes_preserved':True,
        'archive_receipt_after_historical_decision_feature_entries':archive_receipts,
        'feature_nonnull_coverage':coverage,'market_frames':market,
        'historical_measured_receipts':0,'forward_live_received_rows':0,'verified_nq_rows':0,'actual_news_records':0,
        'source_pit_status':'RETROSPECTIVE_NOT_PIT_VERIFIED','execution_permitted':False}
    result['receipt_hash']=content_hash(result)
    return result
