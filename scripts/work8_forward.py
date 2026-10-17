"""Freeze, observe or report local prospective price rules (no data account access)."""
import argparse
import json
from services.trading.bplus.integration.price_forward import PriceForward
from services.trading.bplus.integration.files import read_json
from services.trading.bplus.integration.local_news import open_news_feed


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('operation', choices=['freeze','observe','report']); p.add_argument('--ledger',required=True)
    p.add_argument('--input'); p.add_argument('--source-commit'); p.add_argument('--exposure'); p.add_argument('--contract',default='MNQZ26')
    p.add_argument('--news-inbox')
    a = p.parse_args()
    if a.operation == 'freeze':
        ledger = PriceForward.freeze(a.ledger, context=read_json(a.input), contract=a.contract,
            source_commit=a.source_commit, exposure=read_json(a.exposure))
    else:
        ledger = PriceForward(a.ledger)
    if a.operation == 'observe':
        ledger.observe(read_json(a.input),news_feed=open_news_feed(a.news_inbox) if a.news_inbox else None)
    print(json.dumps(ledger.report(),indent=2,allow_nan=False))


if __name__ == '__main__':
    main()
