"""Import independently verified PIT macro/news receipts into the Work15 SHADOW API.

One-shot bounded replay of *already received* locally validated JSONL rows.
Does not fetch FRED/ALFRED, assert vintage authenticity, scrape Telegram, or
send orders. Existing Work15 source validation is the admission authority.
"""
import argparse
import json
import os
from pathlib import Path
import urllib.request
import pandas as pd

from scripts.work15_macro_news_intake import intake
from services.trading.bplus.work15.features import SERIES


def prepare(macro_path, news_path, now):
    result = intake(macro_path, news_path, now)
    if result['status'] != 'PIT_INTAKE_RESEARCH_ONLY':
        return [], dict(status='BLOCKED',
                        reason='VERIFIED_MACRO_AND_NEWS_REQUIRED',
                        covered_macro_series=result.get('covered_macro_series', []),
                        missing_macro_series=result.get('missing_macro_series', list(SERIES)),
                        news_count=result.get('news_count', 0),
                        errors=result.get('errors', [])[:5],
                        execution_permitted=False)
    rows = result['verified_observations']
    # All 11 macro series plus at least one actual news item are mandatory.
    if len(rows) > 1000:
        return [], dict(status='BLOCKED', reason='BATCH_LIMIT_EXCEEDED',
                        execution_permitted=False)
    return rows, dict(status='READY_FOR_READONLY_RESEARCH_INGEST',
                      macro_count=result['macro_count'],
                      news_count=result['news_count'],
                      execution_permitted=False)


def run(macro_path, news_path, now, token, *, dry_run=True):
    rows, report = prepare(macro_path, news_path, now)
    if not rows or dry_run:
        return report
    if not token or len(token) < 16:
        return dict(status='BLOCKED', reason='SERVICE_TOKEN_NOT_CONFIGURED',
                    execution_permitted=False)
    # One bounded request to the loopback Work15 service; no remote URL accepted.
    payload=json.dumps(dict(observations=rows, execution_permitted=False),
                       ensure_ascii=False).encode('utf-8')
    req=urllib.request.Request('http://127.0.0.1:8765/v1/observations',
        data=payload, method='POST',
        headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=15) as response:
        reply=json.load(response)
    if reply.get('status')!='OBSERVATIONS_STORED' or len(reply.get('accepted',[]))!=len(rows):
        return dict(status='BLOCKED',reason='WORK15_INGEST_NOT_CONFIRMED',
                    execution_permitted=False)
    return dict(status='MACRO_NEWS_OBSERVATIONS_STORED',count=len(rows),
                execution_permitted=False,orders_sent=0)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--macro-jsonl',required=True)
    parser.add_argument('--news-jsonl',required=True)
    parser.add_argument('--commit',action='store_true',
                        help='POST validated observations to local SHADOW journal')
    args=parser.parse_args()
    result=run(Path(args.macro_jsonl),Path(args.news_jsonl),
        pd.Timestamp.now(tz='UTC'),os.environ.get('WORK15_SERVICE_TOKEN',''),
        dry_run=not args.commit)
    print(json.dumps(result,ensure_ascii=False))
    return 0 if result['status'] in (
        'READY_FOR_READONLY_RESEARCH_INGEST','MACRO_NEWS_OBSERVATIONS_STORED') else 2


if __name__=='__main__':
    raise SystemExit(main())
