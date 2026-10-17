"""One bounded read from existing Gold; optional MNQ research, no account/orders."""
import argparse
from datetime import datetime, timezone
import json
from services.trading.bplus.integration.local_news import NewsInbox, read_local, read_export
from services.trading.bplus.integration.files import read_json, parse_bars
from services.trading.bplus.integration.runtime import evaluate


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inbox', required=True); p.add_argument('--initialize', action='store_true')
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument('--gold-origin', help='existing local UI, e.g. http://127.0.0.1:3002')
    source.add_argument('--metadata-jsonl', help='existing Work4 browser export')
    p.add_argument('--bars', help='completed 5m Bar JSON list'); p.add_argument('--contract', default='MNQZ26')
    args = p.parse_args(); inbox = NewsInbox(args.inbox, create=args.initialize)
    receipt = inbox.capture(lambda: read_local(args.gold_origin) if args.gold_origin else read_export(args.metadata_jsonl),
        events=bool(args.gold_origin))
    at = datetime.now(timezone.utc).isoformat(); news = inbox.feed.snapshot(at)
    result = {'capture': receipt, 'news': news, 'actual_news_e2e_verified': False}
    if args.bars:
        result['research'] = evaluate(parse_bars(read_json(args.bars), contract=args.contract, asof=at),
            contract=args.contract, asof=at, news=news)
    print(json.dumps(result, indent=2, allow_nan=False))
    if receipt['status'] != 'OK':
        raise SystemExit(2)


if __name__ == '__main__':
    main()
