from dataclasses import replace
from datetime import datetime, timedelta, timezone
import pytest

from services.trading.core import Bar, ExecutionContext, Signal, generate_signal, evaluate_entry

UTC = timezone.utc


def bars(n=210, direction=1):
    start = datetime(2026, 10, 1, 0, 5, tzinfo=UTC)
    result = []
    for i in range(n):
        price = 24000 + direction * i * 3.0
        result.append(Bar(start + timedelta(minutes=i * 5), price - direction, price + 2, price - 2, price))
    return result


def good_context(now):
    return ExecutionContext(
        now=now, quote_time=now - timedelta(seconds=2),
        source_role="ACTUAL_CME_CONTRACT_REALTIME", actual_contract=True,
        contract_code="MNQZ26", account_equity_usd=100000,
        session_start_equity_usd=100000, realized_pnl_usd=0,
        unrealized_pnl_usd=0, open_positions=0, pending_orders=0,
        broker_authenticated=True, broker_positions_reconciled=True,
        account_is_simulation=True, user_enabled_trading=True,
        emergency_stop=False, latest_broker_error=False,
    )


def test_long_signal_completed_bars():
    signal = generate_signal(bars())
    assert signal.side == "LONG"
    assert signal.stop_distance_points and signal.target_distance_points


def test_short_signal_completed_bars():
    signal = generate_signal(bars(direction=-1))
    assert signal.side == "SHORT"


def test_no_bars_and_short_history_fail_closed():
    assert generate_signal([]).reason == "NO_BARS"
    assert generate_signal(bars(30)).reason == "INSUFFICIENT_HISTORY"


def test_gaps_duplicate_and_future_bar_rejected():
    b = bars()
    assert generate_signal(b[:-1] + [b[-2]]).side == "FLAT"
    assert generate_signal(b[:-8] + b[-7:]).reason == "INCOMPLETE_RECENT_FIVE_MINUTE_HISTORY"
    assert generate_signal(b[:100] + b[101:]).side == "LONG"
    with pytest.raises(ValueError):
        Bar(datetime(2026, 10, 1), 100, 101, 99, 100)


def test_htf_incomplete_bucket_does_not_approve():
    b = bars(211)
    assert generate_signal(b).side in ("LONG", "FLAT")
    assert generate_signal([replace(x, close_time=x.close_time + timedelta(minutes=1)) for x in b]).reason == "FIVE_MINUTE_CLOSE_TIME_REQUIRED"


def test_entry_cannot_use_proxy_or_real_account():
    b = bars()
    signal = generate_signal(b)
    now = b[-1].close_time + timedelta(seconds=5)
    ctx = good_context(now)
    assert evaluate_entry(signal, ctx).allowed
    assert not evaluate_entry(signal, replace(ctx, source_role="REALTIME_TRADFI_PROXY_NOT_CME", actual_contract=False)).allowed
    assert not evaluate_entry(signal, replace(ctx, account_is_simulation=False)).allowed
    assert not evaluate_entry(signal, replace(ctx, quote_time=now - timedelta(minutes=5))).allowed


def test_daily_loss_reconciliation_and_kill_switch():
    signal = generate_signal(bars())
    ctx = good_context(signal.as_of + timedelta(seconds=3))
    assert "DAILY_LOSS_LIMIT_REACHED" in evaluate_entry(signal, replace(ctx, realized_pnl_usd=-1000)).reasons
    assert "POSITIONS_NOT_RECONCILED" in evaluate_entry(signal, replace(ctx, broker_positions_reconciled=False)).reasons
    assert "POSITION_OR_ORDER_ALREADY_EXISTS" in evaluate_entry(signal, replace(ctx, pending_orders=1)).reasons
    assert "TRADING_DISABLED" in evaluate_entry(signal, replace(ctx, emergency_stop=True)).reasons
    assert "BROKER_ERROR_UNRESOLVED" in evaluate_entry(signal, replace(ctx, latest_broker_error=True)).reasons


def test_no_unknown_or_duplicate_order_allowed():
    signal = generate_signal(bars())
    ctx = good_context(signal.as_of + timedelta(seconds=3))
    assert not evaluate_entry(signal, replace(ctx, open_positions=None)).allowed
    assert not evaluate_entry(Signal("FLAT", signal.as_of, "NO_SIGNAL"), ctx).allowed
    assert not evaluate_entry(signal, replace(ctx, contract_code="NQZ26")).allowed
    assert not evaluate_entry(signal, replace(ctx, session_start_equity_usd=None)).allowed


def test_risk_budget_limits_contract_count():
    signal = generate_signal(bars())
    ctx = good_context(signal.as_of + timedelta(seconds=3))
    assert evaluate_entry(signal, replace(ctx, account_equity_usd=100, session_start_equity_usd=100)).contracts == 0
    assert evaluate_entry(signal, ctx).contracts == 1
