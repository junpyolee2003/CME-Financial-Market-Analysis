"""User-accepted Chicago END research convention, retaining original LS rows."""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal, InvalidOperation
import re
from ..evidence.clock_alignment import hypothesis_close
from ..evidence.asof import utc, digest
from ...core import Bar

POLICY = 'LS_CHICAGO_END_RESEARCH_ACCEPTED_20261018'


def normalize_ls(records, *, contract, asof):
    if not re.fullmatch(r'(?:NQ|MNQ)[FGHJKMNQUVXZ]\d{2}', contract):
        raise ValueError('EXACT_LS_CONTRACT_REQUIRED')
    now = utc(asof); accepted = {}; rejected = []; previous = None; conflicts = set()
    for raw in records:
        label = raw.get('provider_local_label') if isinstance(raw, dict) else None
        try:
            if not isinstance(raw, dict) or raw.get('symbol') != contract or raw.get('quarantined') is True:
                raise ValueError('CONTRACT_OR_QUARANTINE')
            close = hypothesis_close(label, zone='America/Chicago', bar_label='END')
            received = utc(raw['source_received_at_utc'])
            if close > now or received > now or received < close:
                raise ValueError('FUTURE_OR_INVALID_RECEIPT')
            if any(isinstance(raw[k], bool) for k in ('open', 'high', 'low', 'close', 'volume')):
                raise ValueError('BOOLEAN_PRICE')
            o, h, l, c = [Decimal(str(raw[k])) for k in ('open', 'high', 'low', 'close')]
            volume = Decimal(str(raw['volume']))
            if any(not v.is_finite() or v <= 0 or v % Decimal('.25') for v in (o, h, l, c)):
                raise ValueError('INVALID_PRICE_OR_TICK')
            if l > min(o, c) or h < max(o, c) or h < l:
                raise ValueError('INVALID_OHLC')
            if not volume.is_finite() or volume < 0 or volume != int(volume):
                raise ValueError('INVALID_VOLUME')
            key = close.isoformat(); values = (o, h, l, c, volume)
            if key in conflicts:
                raise ValueError('CONFLICTING_BAR')
            if key in accepted:
                if accepted[key]['_values'] != values:
                    accepted.pop(key); conflicts.add(key)
                    raise ValueError('CONFLICTING_BAR')
                continue
            if previous is not None and close <= previous:
                raise ValueError('REVERSED_TIME')
            previous = close
            accepted[key] = {'raw': deepcopy(raw), 'contract': contract,
                'provider_local_label': label, 'bar_closed_at_utc': key,
                'source_received_at_utc': received.isoformat(),
                'available_at_utc': max(close, received).isoformat(),
                'open': float(o), 'high': float(h), 'low': float(l), 'close': float(c),
                'volume': int(volume), 'clock_policy': POLICY,
                'clock_accepted_by_policy': True, 'official_clock_attested': False,
                'first_live_receipt_verified': False, '_values': values}
        except (ValueError, TypeError, KeyError, InvalidOperation) as exc:
            rejected.append({'input_hash': digest(raw), 'reason': str(exc), 'provider_local_label': label})
    rows = []; prior = None; segment = -1
    for item in accepted.values():
        item.pop('_values'); t = utc(item['bar_closed_at_utc'])
        if prior is None or t - prior != timedelta(minutes=1): segment += 1
        rows.append({**item, 'segment_id': segment}); prior = t
    return {'version': 'work7.ls.research.v1', 'policy': POLICY, 'rows': rows,
            'quarantined': rejected, 'input_hash': digest(records), 'output_hash': digest(rows),
            'execution_permitted': False}


def five_minute_bars(rows, *, asof):
    """Only complete same-contract/segment blocks; no fill or receipt backdating."""
    now = utc(asof); groups = {}
    for row in rows:
        t = utc(row['bar_closed_at_utc'])
        if utc(row['available_at_utc']) > now or t > now: continue
        end = t.replace(minute=t.minute // 5 * 5)
        if t.minute % 5: end += timedelta(minutes=5)
        groups.setdefault((row['contract'], row['segment_id'], end), []).append(row)
    result = []
    for (_, _, end), group in groups.items():
        if end > now or len(group) != 5: continue
        if [utc(r['bar_closed_at_utc']) for r in group] != [end-timedelta(minutes=i) for i in range(4, -1, -1)]: continue
        result.append(Bar(end, group[0]['open'], max(r['high'] for r in group),
                          min(r['low'] for r in group), group[-1]['close'], sum(r['volume'] for r in group)))
    return tuple(result)
