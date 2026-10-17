"""Explicit one-shot LOCAL Telegram Desktop Gold bot alert metadata intake."""
import argparse
import json
from pathlib import Path
import sys

# Standalone script execution from scripts/ also resolves the repository package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.trading.bplus.news_bridge.telegram_alert_relay import export_file

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",required=True,type=Path,help="User-exported single Telegram Desktop chat result.json")
    p.add_argument("--expected-chat",required=True,help="Exact private chat title; checked but never emitted")
    p.add_argument("--out",required=True,type=Path,help="Fresh metadata-only JSONL output")
    p.add_argument("--receipt",required=True,type=Path,help="Fresh non-sensitive audit JSON")
    a=p.parse_args(argv)
    result=export_file(a.input,a.out,a.receipt,expected_chat=a.expected_chat)
    print(json.dumps({k:result[k] for k in (
        "status","input_messages","matching_alerts","skipped_not_matching_gold_alert",
        "actual_gold_newsitem_rows","news_pit_verified","external_requests","execution_permitted"
    )},sort_keys=True))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
