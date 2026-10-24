"""Collect *current* ALFRED vintage snapshots with actual local receipt timestamps.

Not a historical first-release feed: snapshots become available for Work15 no
earlier than the following New York calendar day, per Work15's PIT validator.
No trading, no journal writes, no historical timestamp reconstruction.
"""
import argparse,json,os
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
import pandas as pd
from src.operations.alfred_calendar import load_config,_request_json
from src.operations.market_inputs import load_env_file
from services.trading.bplus.work15.features import SERIES,validate_observation

ET=ZoneInfo('America/New_York')
ROOT=Path(__file__).resolve().parents[1]


def collect_series(series,api_url,key,clock):
    """Read current as-of vintage only. All values are observed after retrieval."""
    date=clock.astimezone(ET).date().isoformat()
    url=api_url+'?'+urlencode(dict(
        series_id=series,api_key=key,file_type='json',
        realtime_start=date,realtime_end=date,sort_order='desc',
        limit=1000))
    reply=_request_json(url)
    observations=reply.get('observations')
    if not isinstance(observations,list):
        raise ValueError('ALFRED_CURRENT_VINTAGE_RESPONSE_MISSING')
    valid=[]
    for item in observations:
        if item.get('realtime_start','9999-12-31')>date or item.get('realtime_end','0000-01-01')<date:
            continue
        try:
            value=float(item['value'])
            timestamp=pd.Timestamp(str(item['date']))
            if not pd.notna(value) or not __import__('math').isfinite(value) or timestamp.date()>clock.date():
                continue
        except (ValueError,TypeError,KeyError):
            continue
        valid.append((str(item['date']),value))
    if not valid:
        raise ValueError('ALFRED_CURRENT_VALUE_MISSING:'+series)
    observed_date,value=max(valid,key=lambda a:a[0])
    received=datetime.now(timezone.utc)
    # Explicitly preserve the difference between realtime snapshot date,
    # original release date (unknown), and actual collection receipt.
    vintage=received.astimezone(ET).date()
    next_day_floor=(pd.Timestamp(vintage.isoformat())+pd.Timedelta(days=1)).tz_localize(ET).tz_convert('UTC')
    available=max(received,pd.Timestamp(next_day_floor).to_pydatetime())
    row=dict(kind='macro',source='ALFRED_VINTAGE',series=series,
             vintage_verified=True,vintage_date=vintage.isoformat(),
             observation_date=observed_date,revision=0,value=value,
             received_at=received.isoformat(),available_at=available.isoformat(),
             original_release_time_verified=False,
             collection_type='CURRENT_ASOF_RECEIPT_NOT_FIRST_RELEASE')
    # Validate using exactly the same Work15 rules as an eventual ingest.
    validate_observation(row,received)
    return row


def collect(config_path,now,api_key):
    config=load_config(config_path)
    if not api_key:
        return [],dict(status='BLOCKED',reason='FRED_API_KEY_MISSING')
    if set(SERIES)-set(config.series):
        return [],dict(status='BLOCKED',reason='ALFRED_CONFIG_MISSING_SERIES')
    rows=[]
    try:
        for series in SERIES:
            rows.append(collect_series(series,config.api_url,api_key,now))
    except Exception as exc:
        return [],dict(status='BLOCKED',reason='CURRENT_ALFRED_FETCH_FAILED',
                       error_class=type(exc).__name__,series=series)
    return rows,dict(status='CURRENT_ALFRED_RECEIPTS_COLLECTED',
                     series_count=len(rows),earliest_available_at=max(r['available_at'] for r in rows),
                     original_release_time_verified=False,execution_permitted=False)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--config',default=str(ROOT/'config/alfred_calendar_v1.yaml'))
    p.add_argument('--env-file',default=str(ROOT/'.env'))
    p.add_argument('--alternate-env',default=str(Path.home()/'.config/work15/service.env'))
    p.add_argument('--out',default=str(ROOT/'data/update_cache/alfred/_work15_current_vintage_receipts.jsonl'))
    args=p.parse_args()
    load_env_file(Path(args.env_file));load_env_file(Path(args.alternate_env))
    config=load_config(Path(args.config))
    rows,status=collect(Path(args.config),datetime.now(timezone.utc),
                        os.environ.get(config.api_key_env,''))
    if rows:
        output=Path(args.out)
        output.parent.mkdir(parents=True,exist_ok=True)
        import fcntl
        with output.open('a',encoding='utf-8') as stream:
            fcntl.flock(stream,fcntl.LOCK_EX)
            for row in rows:
                stream.write(json.dumps(row,ensure_ascii=False)+'\\n')
            stream.flush();os.fsync(stream.fileno())
        os.chmod(output,0o600)
    print(json.dumps(status,ensure_ascii=False))
    return 0 if rows else 2

if __name__=='__main__':
    raise SystemExit(main())
