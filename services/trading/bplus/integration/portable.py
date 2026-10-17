"""Shared Python/CodeNode permission calculation; no transport or broker calls."""
def scoped_permissions(data):
    if set(data)-{'price_processed','technical_ready','news_ready','model_ready','proposal_present','safety','mode'}:
        raise ValueError('UNKNOWN_READINESS_INPUT')
    mode=data.get('mode')
    if mode not in ('RESEARCH','BACKTEST','OFFLINE_PAPER','DEMO','LIVE'):
        raise ValueError('EXPLICIT_MODE_REQUIRED')
    price=data.get('price_processed') is True and data.get('technical_ready') is True
    safety=data.get('safety',{})
    checks=('ledger_integrity','owner_fence','orders_known','position_reconciled','loss_limit_ok','protection_ok')
    safe=all(safety.get(k) is True for k in checks) and safety.get('duplicate_request') is False
    return {'price_calculation_allowed':price,
        'news_calculation_allowed':price and data.get('news_ready') is True,
        'model_calculation_allowed':price and data.get('model_ready') is True,
        'offline_fake_request_allowed':mode=='OFFLINE_PAPER' and price and data.get('proposal_present') is True and safe,
        'external_order_permitted':False,'execution_permitted':False}
