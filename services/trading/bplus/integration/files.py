"""Common bounded file and completed-bar interchange for local tools."""
import json
from pathlib import Path
from ...core import Bar
from ..quant.contract import timestamp
from .runtime import evaluate


def read_json(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16*1024*1024:
        raise ValueError('BOUNDED_REGULAR_JSON_REQUIRED')
    return json.loads(path.read_text(encoding='utf-8-sig'))


def parse_bars(rows, *, contract='MNQZ26', asof):
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ValueError('BOUNDED_BAR_LIST_REQUIRED')
    bars = [Bar(timestamp(row['close_time']), **{k: row[k] for k in ('open','high','low','close','volume')}) for row in rows]
    if any(b.close_time.minute % 5 or b.close_time.second or b.close_time.microsecond
           or type(b.volume) not in (int,float) or int(b.volume) != b.volume for b in bars):
        raise ValueError('COMPLETED_FIVE_MINUTE_GRID_REQUIRED')
    result = evaluate(bars, contract=contract, asof=asof, mode='BACKTEST')
    if not result['DATA_HEALTH']['price_processed']:
        raise ValueError('INVALID_PRICE_INPUT')
    return bars
